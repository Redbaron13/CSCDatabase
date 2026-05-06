from functools import lru_cache

from commissioner_engine import get_commissioner_bias
from ml_engine import predict_case, train_model


def log(msg):
    print(f"[HYBRID] {msg}")


@lru_cache(maxsize=1)
def get_model_bundle():
    return train_model()


@lru_cache(maxsize=1)
def get_bias():
    return get_commissioner_bias()


def hybrid_predict(input_issues, input_arguments, commissioner=None, vote=None, decision_type=None):
    bundle = get_model_bundle()

    base = predict_case(
        bundle,
        input_issues,
        input_arguments,
        vote=vote,
        decision_type=decision_type
    )

    if base.get("prediction") == "unknown":
        return base

    prob = base["probability_positive"]

    bias = get_bias()

    if commissioner and commissioner in bias:
        commissioner_rate = bias[commissioner]
        log(f"Applying commissioner bias: {commissioner} -> {commissioner_rate}")
        prob = (prob * 0.7) + (commissioner_rate * 0.3)

    return {
        "prediction": "favorable_to_appellant" if prob >= 0.5 else "unfavorable_to_appellant",
        "probability_positive": round(prob, 3),
        "confidence": round(abs(prob - 0.5) * 2, 3),
        "base_probability": base["probability_positive"],
        "commissioner": commissioner
    }
