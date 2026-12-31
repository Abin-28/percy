"""Precision / recall / F1, written by hand (no extra libraries)."""


def _prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "support": tp + fn}


def precision_recall(true_labels: list, predicted: list, labels: list) -> dict:
    """Per-label scores. A label the model never should have used (e.g. "unknown") counts as wrong."""
    pairs = list(zip(true_labels, predicted))
    return {
        lab: _prf(
            tp=sum(1 for t, p in pairs if t == lab and p == lab),
            fp=sum(1 for t, p in pairs if t != lab and p == lab),
            fn=sum(1 for t, p in pairs if t == lab and p != lab),
        )
        for lab in labels
    }


def binary_scores(should_fire: list, did_fire: list) -> dict:
    """Precision / recall for a yes/no decision, e.g. "push an urgent alert"."""
    pairs = list(zip(should_fire, did_fire))
    return _prf(
        tp=sum(1 for s, d in pairs if s and d),
        fp=sum(1 for s, d in pairs if not s and d),
        fn=sum(1 for s, d in pairs if s and not d),
    )


def macro_f1(scores: dict) -> float:
    """Average F1 over the labels, each label weighted the same."""
    return sum(s["f1"] for s in scores.values()) / len(scores) if scores else 0.0


def accuracy(true_labels: list, predicted: list) -> float:
    if not true_labels:
        return 0.0
    return sum(1 for t, p in zip(true_labels, predicted) if t == p) / len(true_labels)
