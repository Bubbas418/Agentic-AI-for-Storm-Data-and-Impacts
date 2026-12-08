
"""Load the saved national LightGBM model and score one storm.

This is a model-inference tool, NOT a live weather alert classifier.
It must only receive features available at the intended prediction time.
"""
import json
from pathlib import Path

import pandas as pd
import lightgbm as lgb

DATA_DIR = Path.home() / 'storm-data'
MODEL_NAME = 'national_primary'


def predict_storm_severity(event_type, magnitude=None, magnitude_type=None,
                           month=None, location_id=None):
    model_path = DATA_DIR / f'severity_lgbm_{MODEL_NAME}.txt'
    metadata_path = DATA_DIR / f'severity_categories_{MODEL_NAME}.json'

    if not model_path.exists() or not metadata_path.exists():
        return {
            'status': 'error',
            'error': 'Saved national model or metadata file is missing'
        }

    metadata = json.loads(
        metadata_path.read_text(encoding='utf-8')
    )

    row = {
        'event_type': event_type,
        'magnitude': magnitude,
        'magnitude_type': magnitude_type,
        'month': month,
        'location_id': location_id
    }

    frame = pd.DataFrame([row])[metadata['features']]

    for col, categories in metadata['categories'].items():
        values = frame[col].astype('string')
        frame[col] = pd.Categorical(
            values.where(values.isin(categories)),
            categories=categories
        )

    for col in ('month', 'magnitude'):
        if col in frame.columns:
            frame[col] = pd.to_numeric(
                frame[col],
                errors='coerce'
            )

    booster = lgb.Booster(model_file=str(model_path))
    probabilities = booster.predict(frame)[0]

    classes = metadata['classes']
    scores = {
        name: round(float(score), 6)
        for name, score in zip(classes, probabilities)
    }

    best = max(scores, key=scores.get)

    return {
        'status': 'ok',
        'predicted_label': best,
        'probabilities': scores,
        'model': MODEL_NAME,
        'warning': 'Experimental impact model; not an official NWS forecast'
    }


def verify_saved_predictions(limit=20):
    """Compare model output with saved historical predictions."""
    import duckdb

    path = DATA_DIR / 'storm.duckdb'

    with duckdb.connect(str(path), read_only=True) as con:
        rows = con.execute('''
            SELECT c.event_id, c.event_type, c.magnitude,
                   c.magnitude_type, c.month, c.location_id,
                   p.predicted_label
            FROM storm_clean c
            JOIN storm_predictions p USING (event_id)
            ORDER BY c.event_id
            LIMIT ?
        ''', [limit]).fetchall()

    matches = 0

    for event_id, event_type, magnitude, mag_type, month, location_id, expected in rows:
        prediction = predict_storm_severity(
            event_type, magnitude, mag_type, month, location_id
        )

        if prediction['status'] != 'ok':
            print(prediction)
            return

        ok = prediction['predicted_label'] == expected
        matches += ok

        print(
            f'event {event_id}: saved={expected}, '
            f'loaded={prediction["predicted_label"]}, match={ok}'
        )

    print(f'Exact label matches: {matches}/{len(rows)}')


if __name__ == '__main__':
    verify_saved_predictions()
