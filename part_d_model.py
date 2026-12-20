"""Compare retention models, measure outreach economics, and score each subscriber out of fold."""

import numpy as np
import pandas as pd
from imblearn.over_sampling import SMOTE
from sklearn.base import clone
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, cross_validate, train_test_split
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
from threadpoolctl import threadpool_limits

from common import OUTPUTS, output_json

SEED = 42
NUMERIC = ["tenure_months", "monthly_charges_inr", "support_calls_30d", "autopay", "tickets_90d",
           "avg_resolution_hours", "high_priority_tickets", "usage_change_pct", "usage_3m_avg_gb"]
LEAKS = ["cancellation_reason", "retention_offer_declined"]
EXPECTED_SAVE = 0.35 * 4800
CONTACT_COST = 500


def save(name, frame, **kwargs):
    frame.to_csv(OUTPUTS / f"{name}.csv", index=False, **kwargs)


def split_features(data):
    X = data[NUMERIC + ["line", "contract"]].copy()
    counts = ["tickets_90d", "high_priority_tickets"]
    X[counts] = X[counts].fillna(0)
    return pd.get_dummies(X, columns=["line", "contract"], drop_first=True).astype(float)


def logistic(class_weight=None):
    return LogisticRegression(class_weight=class_weight, max_iter=1000, random_state=SEED)


def preprocessing():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler())


def estimator(model):
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), clone(model))


def leakage_evidence(data, X, y, train, test):
    flagged = X.assign(cancellation_reason=data.cancellation_reason.fillna("").str.strip().ne("").astype(int),
                       retention_offer_declined=data.retention_offer_declined)
    scan = []
    for name in NUMERIC + LEAKS:
        values = flagged[name].fillna(flagged[name].median())
        auc = roc_auc_score(y, values)
        direction_free = max(auc, 1 - auc)
        scan.append(dict(feature=name, single_feature_auc=direction_free, flagged=direction_free >= .90))
    save("leakage_scan", pd.DataFrame(scan))

    comparisons = []
    for variant, frame in (("clean", X), ("with_leaks", flagged)):
        model = estimator(logistic()).fit(frame.iloc[train], y.iloc[train])
        probability = model.predict_proba(frame.iloc[test])[:, 1]
        coefficients = np.sort(np.abs(model.steps[-1][1].coef_[0]))
        comparisons.append(dict(variant=variant, test_auc=roc_auc_score(y.iloc[test], probability),
                                largest_abs_coefficient=coefficients[-1],
                                median_abs_other_coefficients=np.median(coefficients[:-1])))
    save("leakage_model_comparison", pd.DataFrame(comparisons))


def configurations():
    return {
        "lr": logistic(),
        **{f"knn_k{k}": KNeighborsClassifier(n_neighbors=k, p=2) for k in (3, 5, 7, 9, 11)},
        "knn_k7_manhattan": KNeighborsClassifier(n_neighbors=7, p=1),
        "dt_entropy": DecisionTreeClassifier(criterion="entropy", random_state=SEED),
        "dt_gini": DecisionTreeClassifier(criterion="gini", random_state=SEED),
        "dt_entropy_d4": DecisionTreeClassifier(criterion="entropy", max_depth=4, random_state=SEED),
        **{f"rf_{n}": RandomForestClassifier(n_estimators=n, random_state=SEED) for n in (10, 20, 50, 100)},
        **{f"gb_lr{rate}": GradientBoostingClassifier(learning_rate=rate, max_depth=3, n_estimators=100,
                                                      random_state=SEED) for rate in (.1, .5)},
    }


def compare_cv(X, y, cv):
    rows = []
    for name, model in configurations().items():
        scores = cross_validate(estimator(model), X, y, cv=cv, scoring=("f1", "roc_auc", "accuracy"),
                                return_train_score=True, error_score="raise")
        mean_auc = scores["test_roc_auc"].mean()
        sd = scores["test_roc_auc"].std(ddof=1)
        rows.append(dict(model=name, cv_f1_mean=scores["test_f1"].mean(), cv_f1_std=scores["test_f1"].std(ddof=1),
                         cv_auc_mean=mean_auc, cv_auc_std=sd, cv_auc_low=mean_auc - 2 * sd, cv_auc_high=mean_auc + 2 * sd,
                         cv_accuracy_mean=scores["test_accuracy"].mean(), train_accuracy_mean=scores["train_accuracy"].mean(),
                         fit_seconds_mean=scores["fit_time"].mean()))
    save("model_comparison", pd.DataFrame(rows))


def binary_metrics(y, selected):
    return dict(precision=precision_score(y, selected, zero_division=0), recall=recall_score(y, selected),
                f1=f1_score(y, selected, zero_division=0))


def compare_imbalance(X_train, X_test, y_train, y_test):
    prep = preprocessing().fit(X_train)
    train, test = prep.transform(X_train), prep.transform(X_test)
    balanced_X, balanced_y = SMOTE(random_state=SEED).fit_resample(train, y_train)
    results = []
    scenarios = (("none", train, y_train, None), ("class_weight_balanced", train, y_train, "balanced"),
                 ("smote", balanced_X, balanced_y, None))
    for strategy, training, labels, weight in scenarios:
        model = logistic(class_weight=weight).fit(training, labels)
        probability = model.predict_proba(test)[:, 1]
        selected = probability >= .5
        results.append(dict(strategy=strategy, accuracy=accuracy_score(y_test, selected),
                            **binary_metrics(y_test, selected), roc_auc=roc_auc_score(y_test, probability)))
        if strategy == "none":
            original, original_probability = model, probability
    save("imbalance_comparison", pd.DataFrame(results))
    return original, original_probability, len(balanced_y), int(balanced_y.sum())


def evaluate_thresholds(y, probability):
    results = []
    for threshold in (step / 100 for step in range(10, 71, 5)):
        selected = probability >= threshold
        _, fp, fn, tp = confusion_matrix(y, selected, labels=[0, 1]).ravel().tolist()
        net = round(EXPECTED_SAVE * tp - CONTACT_COST * (tp + fp))
        results.append(dict(threshold=threshold, tp=tp, fp=fp, fn=fn, **binary_metrics(y, selected), net_value_inr=net))
    save("threshold_table", pd.DataFrame(results))
    best_net = max(results, key=lambda row: (row["net_value_inr"], -row["threshold"]))
    best_f1 = max(results, key=lambda row: (row["f1"], -row["threshold"]))
    output_json("chosen_threshold", dict(threshold=best_net["threshold"], net_value_inr=best_net["net_value_inr"],
                                        f1_optimal_threshold=best_f1["threshold"],
                                        net_value_at_f1_optimal_inr=best_f1["net_value_inr"]))
    print("threshold,net_value_inr_at_doubled_contact_cost")
    for row in results:
        sensitivity = round(EXPECTED_SAVE * row["tp"] - 2 * CONTACT_COST * (row["tp"] + row["fp"]))
        print(f"{row['threshold']:.2f},{sensitivity}")
    return best_net["threshold"]


def score_subscribers(data, X, y, cv, threshold):
    probabilities = cross_val_predict(estimator(logistic()), X, y, cv=cv, method="predict_proba")[:, 1]
    rounded = np.round(probabilities, 4)
    band = np.select([rounded >= threshold, rounded >= threshold / 2], ["High", "Medium"], default="Low")
    scores = pd.DataFrame(dict(subscriber_id=data.subscriber_id, churn_probability=rounded, risk_band=band))
    save("churn_scores", scores, float_format="%.4f")
    counts, churn_rates = {}, {}
    for label in ("High", "Medium", "Low"):
        mask = band == label
        counts[label] = int(mask.sum())
        churn_rates[label] = float(y[mask].mean()) if mask.any() else None
    output_json("churn_scores_summary", dict(oof_roc_auc=roc_auc_score(y, probabilities), threshold=threshold,
                                             rows_per_band=counts, churn_rate_per_band=churn_rates))


def run():
    data = pd.read_csv(OUTPUTS / "subscriber_features.csv")
    if not data.subscriber_id.is_monotonic_increasing or not data.subscriber_id.is_unique:
        raise ValueError("Expected one feature row per subscriber in subscriber-ID order")
    X, y = split_features(data), data.churned
    train, test = train_test_split(np.arange(len(data)), test_size=.2, stratify=y, random_state=SEED)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    with threadpool_limits(limits=1):
        leakage_evidence(data, X, y, train, test)
        compare_cv(X.iloc[train], y.iloc[train], cv)
        model, probability, smote_rows, smote_churners = compare_imbalance(X.iloc[train], X.iloc[test], y.iloc[train], y.iloc[test])
        threshold = evaluate_thresholds(y.iloc[test], probability)
        save("lr_coefficients", pd.DataFrame(dict(feature=X.columns, coefficient=model.coef_[0])))
        score_subscribers(data, X, y, cv, threshold)
    output_json("split_and_baseline", dict(train_rows=len(train), test_rows=len(test),
                                          train_churners=int(y.iloc[train].sum()), test_churners=int(y.iloc[test].sum()),
                                          lazy_accuracy=float(y.iloc[test].eq(0).mean()), lazy_recall=0,
                                          smote_train_rows=smote_rows, smote_train_churners=smote_churners))


if __name__ == "__main__":
    run()
