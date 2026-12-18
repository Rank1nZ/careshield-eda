"""Document model (M4): predicts the cancer type from the text of a pathology report.

TF-IDF on word n-grams and character n-grams (robust to abbreviations and OCR
typos) followed by a multinomial logistic regression, which also gives a
probability that is used as the confidence of each prediction.
"""
from dataclasses import dataclass
import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.pipeline import FeatureUnion, Pipeline

MODEL_NAME = "pathology_report_classifier"
FAMILY = "document_classifier"


def build() -> Pipeline:
    features = FeatureUnion([
        ("words", TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
        ("chars", TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)),
    ])
    return Pipeline([("features", features), ("clf", LogisticRegression(C=8.0, max_iter=2000))])


@dataclass
class Prediction:
    cancer_type_code: str
    confidence: float


def train(texts, labels) -> Pipeline:
    return build().fit(list(texts), list(labels))


def predict(model: Pipeline, texts) -> list:
    proba = model.predict_proba(list(texts))
    classes = model.classes_
    return [Prediction(str(classes[i]), float(p[i])) for p, i in zip(proba, proba.argmax(axis=1))]


def evaluate(model: Pipeline, texts, labels, threshold: float = 0.6) -> dict:
    """Accuracy and macro-F1, plus the share of predictions below the confidence threshold."""
    preds = predict(model, texts)
    y_pred = [p.cancer_type_code for p in preds]
    conf = np.array([p.confidence for p in preds])
    return {"accuracy": round(float(accuracy_score(labels, y_pred)), 4),
            "macro_f1": round(float(f1_score(labels, y_pred, average="macro")), 4),
            "low_confidence_share": round(float((conf < threshold).mean()), 4),
            "n": len(labels)}


def save(model: Pipeline, path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)


def load(path) -> Pipeline:
    return joblib.load(path)
