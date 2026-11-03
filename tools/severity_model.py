import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier, early_stopping, log_evaluation
from sklearn.metrics import confusion_matrix, f1_score, recall_score

DATA_FOLDER = Path.home() / "storm-data"
DB_PATH = DATA_FOLDER / "storm.duckdb"
LABELS = ["none", "minor", "significant", "severe"]
CATEGORICAL = ["event_type", "magnitude_type", "cz_name"]
FEATURES = ["event_type", "magnitude", "magnitude_type", "cz_name", "month"]


def check_scores(name, actual, guesses):
    # labels= makes sure the order stays the same even if one class is missing
    macro_f1 = f1_score(actual, guesses, labels=LABELS, average="macro", zero_division=0)
    severe_recall = recall_score(
        actual, guesses, labels=["severe"], average="macro", zero_division=0
    )
    print(f"{name}: macro F1 = {macro_f1:.3f}, severe recall = {severe_recall:.3f}")
    print("Confusion matrix (rows=true, columns=predicted):")
    print(pd.DataFrame(confusion_matrix(actual, guesses, labels=LABELS), index=LABELS, columns=LABELS))
    print()
    return {"model": name, "macro_f1": macro_f1, "severe_recall": severe_recall,
            "test_rows": len(actual), "severe_test_rows": int((actual == "severe").sum())}


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Could not find {DB_PATH}")

    with duckdb.connect(str(DB_PATH)) as con:
        data = con.execute("""
            SELECT event_id, year, severity, event_type, magnitude,
                   magnitude_type, cz_name, month
            FROM storm_clean
            WHERE severity IS NOT NULL
        """).df()

        # We only train with rows that have labels we actually defined.
        data = data[data["severity"].isin(LABELS)].copy()
        train = data[(data["year"] >= 1996) & (data["year"] <= 2019)].copy()
        val = data[(data["year"] >= 2020) & (data["year"] <= 2022)].copy()
        test = data[(data["year"] >= 2023) & (data["year"] <= 2024)].copy()

        if train.empty or val.empty or test.empty:
            raise ValueError("One of the year splits is empty. Check the data and severity labels.")
        if train["severity"].nunique() < 2:
            raise ValueError("Need at least two severity classes in training.")

        print(f"Rows: train={len(train):,}, validation={len(val):,}, test={len(test):,}")
        print("Test severity counts:")
        print(test["severity"].value_counts().reindex(LABELS, fill_value=0).to_string())
        print()

        # Only learn possible category names from TRAINING rows.
        # Anything new in validation/test becomes NaN, which LightGBM can use.
        category_lists = {}
        for col in CATEGORICAL:
            # Convert categories to strings so we can save them in a JSON file.
            for frame in [train, val, test]:
                frame[col] = frame[col].astype("string")
            categories = train[col].dropna().unique().tolist()
            category_lists[col] = categories
            for frame in [train, val, test]:
                # Blank out values not seen in training first (avoids the pandas warning).
                frame[col] = frame[col].where(frame[col].isin(categories))
                frame[col] = pd.Categorical(frame[col], categories=categories)

        for frame in [train, val, test]:
            frame["magnitude"] = pd.to_numeric(frame["magnitude"], errors="coerce")
            frame["month"] = pd.to_numeric(frame["month"], errors="coerce")

        y_train = train["severity"]
        y_val = val["severity"]
        y_test = test["severity"]
        X_train, X_val, X_test = train[FEATURES], val[FEATURES], test[FEATURES]

        # Baseline 1 just guesses the most common class from training.
        common = y_train.value_counts().idxmax()
        baseline1 = np.full(len(test), common)

        # Baseline 2: most common severity for each event type in training.
        # Use original text for the lookup so new event types fall back to baseline 1.
        train_types = data.loc[train.index, "event_type"]
        test_types = data.loc[test.index, "event_type"]
        type_label = (
            pd.DataFrame({"event_type": train_types, "severity": y_train})
            .groupby("event_type")["severity"]
            .agg(lambda values: values.value_counts().idxmax())
        )
        baseline2 = test_types.map(type_label).fillna(common).to_numpy()

        print("Training LightGBM...")
        model = LGBMClassifier(
            n_estimators=1000,
            learning_rate=0.05,
            class_weight="balanced",
            random_state=42,
            verbosity=-1,
        )
        # Use validation for early stopping, NOT the test years.
        model.fit(
            X_train, y_train,
            eval_set=[(X_val, y_val)],
            eval_metric="multi_logloss",
            callbacks=[early_stopping(40, verbose=False), log_evaluation(0)],
        )
        predicted = model.predict(X_test)
        probabilities = model.predict_proba(X_test)
        print(f"Best boosting iteration: {model.best_iteration_}")
        print()

        # Keep the trained model for scoring new storms later.
        model_path = DATA_FOLDER / "severity_lgbm.txt"
        metadata_path = DATA_FOLDER / "severity_categories.json"
        model.booster_.save_model(str(model_path))
        metadata = {
            "features": FEATURES,
            "categorical_columns": CATEGORICAL,
            "categories": category_lists,
            "classes": model.classes_.tolist(),
            "best_iteration": int(model.best_iteration_),
        }
        with metadata_path.open("w", encoding="utf-8") as file:
            json.dump(metadata, file, indent=2)
        print(f"Saved model: {model_path}")
        print(f"Saved categories: {metadata_path}")
        print("New storms must use the same feature order and category lists.")
        print()

        scores = [
            check_scores("Always most common", y_test, baseline1),
            check_scores("Most common by event type", y_test, baseline2),
            check_scores("LightGBM", y_test, predicted),
        ]

        print("Feature importance (gain from splits):")
        importance = pd.DataFrame({
            "feature": FEATURES,
            "importance": model.booster_.feature_importance(importance_type="gain"),
        }).sort_values("importance", ascending=False)
        print(importance.to_string(index=False))

        # predict_proba columns follow model.classes_, NOT necessarily LABELS order.
        preds = test[["event_id"]].copy()
        preds["true_label"] = y_test.to_numpy()
        preds["predicted_label"] = predicted
        for label in LABELS:
            if label in model.classes_:
                idx = list(model.classes_).index(label)
                preds[f"prob_{label}"] = probabilities[:, idx]
            else:
                preds[f"prob_{label}"] = 0.0

        metrics = pd.DataFrame(scores)
        con.register("prediction_data", preds)
        con.register("metric_data", metrics)
        con.execute("CREATE OR REPLACE TABLE storm_predictions AS SELECT * FROM prediction_data")
        con.execute("CREATE OR REPLACE TABLE storm_model_metrics AS SELECT * FROM metric_data")
        print(f"Saved storm_predictions: {len(preds):,} rows")
        print(f"Saved storm_model_metrics: {len(metrics)} rows")
        print("Finished. You can upload both tables now.")


if __name__ == "__main__":
    main()