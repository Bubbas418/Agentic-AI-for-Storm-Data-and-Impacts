
"""
severity_model.py

Train LightGBM to predict storm severity using national data.

Three experiments:
1. National model with location
2. National model without location
3. National model using sensitivity labels

Compare each model against two simple baselines.

Train: 1996-2019
Validation: 2020-2022
Test: 2023-2024

Uses only information known when the storm starts.
"""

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

BASE_FEATURES = [
    "event_type",
    "magnitude",
    "magnitude_type",
    "month"
]

LOCATION_FEATURE = "location_id"

EXPECTED_ROWS = 1_708_370
EXPECTED_TEXAS_ROWS = 125_419


def check_scores(name, actual, guesses):
    """Print the model scores and confusion matrix."""

    actual = np.asarray(actual)
    guesses = np.asarray(guesses)

    macro_f1 = f1_score(
        actual,
        guesses,
        labels=LABELS,
        average="macro",
        zero_division=0
    )

    severe_recall = recall_score(
        actual,
        guesses,
        labels=["severe"],
        average="macro",
        zero_division=0
    )

    matrix = confusion_matrix(
        actual,
        guesses,
        labels=LABELS
    )

    print(f"\n{name}")
    print(f"Macro F1: {macro_f1:.3f}")
    print(f"Severe recall: {severe_recall:.3f}")

    print("Confusion matrix (rows=true, columns=predicted):")
    print(
        pd.DataFrame(
            matrix,
            index=LABELS,
            columns=LABELS
        ).to_string()
    )

    return {
        "model": name,
        "macro_f1": float(macro_f1),
        "severe_recall": float(severe_recall),
        "test_rows": len(actual),
        "severe_test_rows": int((actual == "severe").sum()),
        "severe_caught": int(matrix[3, 3])
    }


def prepare_categories(train, val, test, features):
    """Make sure all datasets use categories from training only."""

    categorical = [
        col for col in features
        if col in ["event_type", "magnitude_type", "location_id"]
    ]

    category_lists = {}

    for col in categorical:

        # Turn category names into strings
        for frame in [train, val, test]:
            frame[col] = frame[col].astype("string")

        # Only learn categories from the training years
        categories = train[col].dropna().unique().tolist()
        category_lists[col] = categories

        for frame in [train, val, test]:

            # Unknown categories become missing
            frame[col] = frame[col].where(
                frame[col].isin(categories)
            )

            frame[col] = pd.Categorical(
                frame[col],
                categories=categories
            )

    # Convert numeric columns
    for frame in [train, val, test]:

        frame["magnitude"] = pd.to_numeric(
            frame["magnitude"],
            errors="coerce"
        )

        frame["month"] = pd.to_numeric(
            frame["month"],
            errors="coerce"
        )

    return category_lists


def save_model(model, name, features, categories, label_column):
    """Save the LightGBM model and its category information."""

    model_path = DATA_FOLDER / f"severity_lgbm_{name}.txt"

    json_path = DATA_FOLDER / f"severity_categories_{name}.json"

    model.booster_.save_model(
        str(model_path),
        num_iteration=model.best_iteration_
    )

    metadata = {
        "model_name": name,
        "scope": "national",
        "label_column": label_column,
        "features": features,
        "categorical_columns": list(categories.keys()),
        "categories": categories,
        "classes": model.classes_.tolist(),
        "best_iteration": int(model.best_iteration_),
        "train_years": [1996, 2019],
        "validation_years": [2020, 2022],
        "test_years": [2023, 2024]
    }

    with json_path.open("w", encoding="utf-8") as file:
        json.dump(metadata, file, indent=2)

    print("Saved model:", model_path)
    print("Saved categories:", json_path)


def train_model(data, name, label_column, use_location):
    """Train and evaluate one LightGBM experiment."""

    print("\n" + "=" * 55)
    print("Experiment:", name)
    print("=" * 55)

    features = BASE_FEATURES.copy()

    if use_location:
        features.append(LOCATION_FEATURE)

    # Only use storms that have a severity label
    labeled = data[
        data[label_column].isin(LABELS)
    ].copy()

    train = labeled[
        labeled["year"].between(1996, 2019)
    ].copy()

    val = labeled[
        labeled["year"].between(2020, 2022)
    ].copy()

    test = labeled[
        labeled["year"].between(2023, 2024)
    ].copy()

    if train.empty or val.empty or test.empty:
        raise ValueError("One of the year splits is empty.")

    if set(train[label_column].unique()) != set(LABELS):
        raise ValueError("Training data is missing a severity class.")

    print(f"Training rows: {len(train):,}")
    print(f"Validation rows: {len(val):,}")
    print(f"Test rows: {len(test):,}")
    print("Features:", features, flush=True)

    y_train = train[label_column].copy()
    y_val = val[label_column].copy()
    y_test = test[label_column].copy()

    # Baseline 1: always guess the most common class
    common = y_train.value_counts().idxmax()
    baseline1 = np.full(len(test), common)

    # Baseline 2: guess the most common class for each event type
    type_labels = (
        train.groupby("event_type", dropna=True)[label_column]
        .agg(lambda x: x.value_counts().idxmax())
    )

    baseline2 = (
        test["event_type"]
        .map(type_labels)
        .fillna(common)
        .to_numpy()
    )

    # Convert categorical features
    category_lists = prepare_categories(
        train, val, test, features
    )

    X_train = train[features]
    X_val = val[features]
    X_test = test[features]

    print("\nTraining LightGBM...", flush=True)

    # Faster settings for the national data
    model = LGBMClassifier(
        n_estimators=300,
        learning_rate=0.05,
        num_leaves=15,
        max_bin=127,
        max_cat_threshold=16,
        min_data_per_group=100,
        min_child_samples=100,
        class_weight="balanced",
        random_state=42,
        verbosity=-1,
        n_jobs=4
    )

    print("Starting model training...", flush=True)

    model.fit(
        X_train,
        y_train,
        eval_set=[(X_val, y_val)],
        eval_metric="multi_logloss",
        callbacks=[
            early_stopping(25, verbose=True),
            log_evaluation(25)
        ]
    )

    print("\nTraining finished!", flush=True)
    print("Best iteration:", model.best_iteration_)

    predicted = model.predict(X_test)
    probabilities = model.predict_proba(X_test)

    # Evaluate both baselines and LightGBM
    scores = []

    for model_name, guesses in [
        ("Always most common", baseline1),
        ("Most common by event type", baseline2),
        ("LightGBM", predicted)
    ]:

        result = check_scores(
            model_name,
            y_test,
            guesses
        )

        result["scope"] = "national"
        result["experiment"] = name
        result["label_rule"] = label_column
        result["location_used"] = use_location

        scores.append(result)

    # Feature importance
    importance = pd.DataFrame({
        "feature": features,
        "importance": model.booster_.feature_importance(
            importance_type="gain"
        )
    }).sort_values(
        "importance",
        ascending=False
    )

    print("\nFeature importance:")
    print(importance.to_string(index=False))

    # Save this model and its categories
    save_model(
        model,
        name,
        features,
        category_lists,
        label_column
    )

    predictions = None

    # Only save test predictions from the main model
    if name == "national_primary":

        predictions = test[["event_id"]].copy()

        predictions["true_label"] = y_test.to_numpy()
        predictions["predicted_label"] = predicted

        # LightGBM probability order comes from model.classes_
        for label in LABELS:

            if label in model.classes_:

                idx = list(model.classes_).index(label)

                predictions[f"prob_{label}"] = (
                    probabilities[:, idx]
                )

            else:
                predictions[f"prob_{label}"] = 0.0

        predictions["scope"] = "national"
        predictions["model_name"] = name

    return scores[2], scores[:2], predictions


def main():

    if not DB_PATH.is_file():
        raise FileNotFoundError(
            f"Database not found: {DB_PATH}"
        )

    with duckdb.connect(str(DB_PATH)) as con:

        # Make sure national data is loaded
        count = con.execute("""
            SELECT COUNT(*) FROM storm_clean
        """).fetchall()[0][0]

        if count != EXPECTED_ROWS:
            raise SystemExit(
                f"Expected {EXPECTED_ROWS:,} rows, found {count:,}"
            )

        # Make sure we still have Texas backups
        texas_count = con.execute("""
            SELECT COUNT(*) FROM storm_clean_tx
        """).fetchall()[0][0]

        texas_metrics = con.execute("""
            SELECT COUNT(*) FROM storm_model_metrics_tx
        """).fetchall()[0][0]

        texas_predictions = con.execute("""
            SELECT COUNT(*) FROM storm_predictions_tx
        """).fetchall()[0][0]

        if (
            texas_count != EXPECTED_TEXAS_ROWS
            or texas_metrics != 3
            or texas_predictions != 11_944
        ):
            raise SystemExit("Texas backups do not match.")

        print("National rows:", f"{count:,}")
        print("Texas backups verified.")

        print("\nLoading national training data...")

        data = con.execute("""
            SELECT
                event_id,
                year,
                severity,
                severity_sensitivity,
                event_type,
                magnitude,
                magnitude_type,
                location_id,
                month
            FROM storm_clean
            WHERE year BETWEEN 1996 AND 2024
        """).df()

        # First experiment: national model with location
        primary, baselines, predictions = train_model(
            data,
            "national_primary",
            "severity",
            True
        )

        # Second experiment: remove location feature
        no_location, _, _ = train_model(
            data,
            "national_no_location",
            "severity",
            False
        )

        # Third experiment: alternate severity labels
        sensitivity, _, _ = train_model(
            data,
            "national_sensitivity",
            "severity_sensitivity",
            True
        )

        # Save the comparison
        metrics = pd.DataFrame(
            baselines + [
                primary,
                no_location,
                sensitivity
            ]
        )

        print("\n" + "=" * 55)
        print("FINAL MODEL COMPARISON")
        print("=" * 55)

        print(
            metrics[[
                "model",
                "experiment",
                "macro_f1",
                "severe_recall",
                "severe_caught"
            ]].to_string(index=False)
        )

        # Save predictions and metrics
        con.register("prediction_data", predictions)
        con.register("metric_data", metrics)

        con.execute("BEGIN TRANSACTION")

        try:

            con.execute("""
                CREATE OR REPLACE TABLE storm_predictions AS
                SELECT * FROM prediction_data
            """)

            con.execute("""
                CREATE OR REPLACE TABLE storm_model_metrics AS
                SELECT * FROM metric_data
            """)

            saved_predictions = con.execute("""
                SELECT COUNT(*) FROM storm_predictions
            """).fetchall()[0][0]

            saved_metrics = con.execute("""
                SELECT COUNT(*) FROM storm_model_metrics
            """).fetchall()[0][0]

            if saved_predictions != len(predictions):
                raise ValueError("Prediction count mismatch.")

            if saved_metrics != len(metrics):
                raise ValueError("Metrics count mismatch.")

            con.execute("COMMIT")

        except Exception:
            con.execute("ROLLBACK")
            raise

        finally:
            con.unregister("prediction_data")
            con.unregister("metric_data")

        print("\nSaved storm_predictions:", saved_predictions)
        print("Saved storm_model_metrics:", saved_metrics)

    print("\nNational LightGBM experiments finished!")
    print("Texas model results were not changed.")


if __name__ == "__main__":
    main()
