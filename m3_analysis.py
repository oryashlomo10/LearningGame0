"""M3 evaluation: one grouped train/test split, model comparison and examples."""

import html
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, precision_score, recall_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.tree import DecisionTreeClassifier

ROOT = Path(__file__).parent
DATA_PATH = ROOT / "data" / "assistments_clean.csv"
PAGE_PATH = ROOT / "docs" / "index.html"
RANDOM_SEED = 42
TEST_SIZE = 0.25
SAMPLE_SIZE = 30
RARE_CLASS_FRACTION = 0.10
RULE_ACCURACY_THRESHOLD = 0.60
FEATURES = ["prior_attempts", "prior_accuracy"]
MODEL_NAMES = ["Logistic Regression", "Decision Tree", "Random Forest"]
BASELINE_NAME = "Baseline — הרוב"
RULE_NAME = "כלל פשוט — דיוק קודם ≥60%"
ALL_METHOD_NAMES = [BASELINE_NAME, RULE_NAME] + MODEL_NAMES


def _validate_data(data):
    required = {"user_id", "skill_id", "opportunity", "correct"}
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"Dataset is missing columns: {', '.join(sorted(missing))}")
    frame = data[["user_id", "skill_id", "opportunity", "correct"]].copy()
    if frame.isna().any().any():
        raise ValueError("M3 input contains missing values in required columns")
    frame["opportunity"] = pd.to_numeric(frame["opportunity"], errors="raise")
    frame["correct"] = pd.to_numeric(frame["correct"], errors="raise")
    if not frame["correct"].isin([0, 1]).all():
        raise ValueError("correct must contain only 0 and 1")
    if frame["user_id"].nunique() < 2:
        raise ValueError("at least two students are required for a grouped split")
    return frame


def _history_features(frame):
    """Create pre-answer features using only earlier answers by this student/topic."""
    ordered = frame.copy()
    ordered["_source_order"] = np.arange(len(ordered))
    ordered = ordered.sort_values(
        ["user_id", "skill_id", "opportunity", "_source_order"], kind="mergesort"
    )
    grouped = ordered.groupby(["user_id", "skill_id"], sort=False)
    ordered["prior_attempts"] = grouped.cumcount().clip(upper=30)
    prior_correct = grouped["correct"].cumsum() - ordered["correct"]
    ordered["prior_accuracy"] = (
        prior_correct.div(ordered["prior_attempts"].replace(0, np.nan))
        .fillna(0.5)
        .clip(0, 1)
    )
    return ordered.sort_values("_source_order", kind="mergesort").reset_index(drop=True)


def _split_before_features(frame):
    """Split by student first so no student can appear on both sides."""
    splitter = GroupShuffleSplit(
        n_splits=1, test_size=TEST_SIZE, random_state=RANDOM_SEED
    )
    train_idx, test_idx = next(
        splitter.split(frame, frame["correct"], groups=frame["user_id"])
    )
    train_raw = frame.iloc[train_idx].copy()
    test_raw = frame.iloc[test_idx].copy()
    train_users = set(train_raw["user_id"])
    test_users = set(test_raw["user_id"])
    if train_users.intersection(test_users):
        raise AssertionError("a student appears in both train and test")
    return train_raw, test_raw


def _make_models():
    return {
        "Logistic Regression": LogisticRegression(max_iter=1000, random_state=RANDOM_SEED),
        "Decision Tree": DecisionTreeClassifier(max_depth=8, random_state=RANDOM_SEED),
        "Random Forest": RandomForestClassifier(
            n_estimators=100, max_depth=10, n_jobs=-1, random_state=RANDOM_SEED
        ),
    }


def _simple_rule(features, majority_label):
    """Keep the majority prediction for cold-start; otherwise require 60% history."""
    has_history = features["prior_attempts"] > 0
    return np.where(
        has_history,
        features["prior_accuracy"] >= RULE_ACCURACY_THRESHOLD,
        majority_label,
    ).astype(int)


def _score(y_true, y_pred, train_recall):
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    test_recall = float(recall_score(y_true, y_pred, zero_division=0))
    train_recall = float(train_recall)
    return {
        "missed_correct": int(fn),
        "false_correct": int(fp),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "recall": test_recall,
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "train_recall": train_recall,
        "recall_gap_pp": (train_recall - test_recall) * 100,
        "test_rows": int(len(y_true)),
        "true_negative": int(tn),
        "true_positive": int(tp),
    }


def _sample_test(test, predictions, model_names):
    """Pick a fixed-seed random sample, balancing only when a class is rare."""
    if len(test) < SAMPLE_SIZE:
        raise ValueError(f"test set must contain at least {SAMPLE_SIZE} rows")
    label_counts = test["correct"].value_counts()
    minority_fraction = float(label_counts.min() / len(test))
    if minority_fraction < RARE_CLASS_FRACTION:
        if int(label_counts.min()) < SAMPLE_SIZE // 2:
            raise ValueError("not enough rows in the rare class to sample 15 per class")
        sample = (
            test.groupby("correct", group_keys=False)
            .sample(n=SAMPLE_SIZE // 2, random_state=RANDOM_SEED)
            .sample(frac=1, random_state=RANDOM_SEED)
        )
        sampling_method = "15 rows from each class because the minority class is rare"
    else:
        sample = test.sample(n=SAMPLE_SIZE, random_state=RANDOM_SEED)
        sampling_method = "random sample from the full test set; class is not rare"

    sample_indexes = sample.index
    rows = []
    for index, row in sample.iterrows():
        rows.append({
            "prior_attempts": int(row["prior_attempts"]),
            "prior_accuracy": round(float(row["prior_accuracy"]), 3),
            "actual": int(row["correct"]),
            "predictions": {
                name: int(predictions[name].loc[index]) for name in model_names
            },
        })
    return rows, sampling_method


def evaluate(data):
    """Fit three models and two simple references on one student-grouped split."""
    raw = _validate_data(data)
    train_raw, test_raw = _split_before_features(raw)
    train = _history_features(train_raw)
    test = _history_features(test_raw)
    x_train = train[FEATURES]
    y_train = train["correct"].astype(int)
    x_test = test[FEATURES]
    y_test = test["correct"].astype(int)
    majority_label = int(y_train.mode().iloc[0])

    predictions = {
        BASELINE_NAME: pd.Series(majority_label, index=test.index, dtype=int),
        RULE_NAME: pd.Series(_simple_rule(x_test, majority_label), index=test.index),
    }
    train_predictions = {
        BASELINE_NAME: pd.Series(majority_label, index=train.index, dtype=int),
        RULE_NAME: pd.Series(_simple_rule(x_train, majority_label), index=train.index),
    }
    estimators = _make_models()
    for name, estimator in estimators.items():
        estimator.fit(x_train, y_train)
        predictions[name] = pd.Series(estimator.predict(x_test), index=test.index)
        train_predictions[name] = pd.Series(estimator.predict(x_train), index=train.index)

    results = {}
    ordered_names = [BASELINE_NAME, RULE_NAME] + MODEL_NAMES
    for name in ordered_names:
        train_recall = recall_score(
            y_train, train_predictions[name], zero_division=0
        )
        results[name] = _score(y_test, predictions[name], train_recall)

    samples, sampling_method = _sample_test(test, predictions, ALL_METHOD_NAMES)
    minority_fraction = float(y_test.value_counts().min() / len(y_test))
    return {
        "random_seed": RANDOM_SEED,
        "test_fraction": TEST_SIZE,
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "train_students": int(train_raw["user_id"].nunique()),
        "test_students": int(test_raw["user_id"].nunique()),
        "positive_rate_test": float(y_test.mean()),
        "minority_fraction_test": minority_fraction,
        "minority_label_test": int(y_test.value_counts().idxmin()),
        "sampling_method": sampling_method,
        "features": FEATURES,
        "models": ordered_names,
        "results": results,
        "samples": samples,
    }


def _format_percent(value):
    return f"{value * 100:.1f}%"


def build_html(report, path=PAGE_PATH):
    """Write a static, self-contained GitHub Pages report with no model runtime."""
    rows = []
    for name in report["models"]:
        item = report["results"][name]
        rows.append(
            "<tr>"
            f"<th scope=\"row\">{html.escape(name)}</th>"
            f"<td>{item['missed_correct']}</td>"
            f"<td>{item['false_correct']}</td>"
            f"<td>{_format_percent(item['accuracy'])}</td>"
            f"<td>{_format_percent(item['recall'])}</td>"
            f"<td>{_format_percent(item['precision'])}</td>"
            f"<td>{_format_percent(item['train_recall'])}</td>"
            f"<td>{item['recall_gap_pp']:.1f}</td>"
            "</tr>"
        )

    safe_report = json.dumps(report, ensure_ascii=False).replace("<", "\\u003c")
    sample_table = "".join(
        "<tr>"
        f"<td>{index}</td>"
        f"<td>{sample['prior_attempts']}</td>"
        f"<td>{sample['prior_accuracy']:.0%}</td>"
        f"<td>{'נכון' if sample['actual'] else 'שגוי'}</td>"
        + "".join(
            f"<td class=\"model-prediction\" data-model=\"{html.escape(name)}\">"
            f"{'נכון' if sample['predictions'][name] else 'שגוי'}</td>"
            f"<td class=\"model-check\" data-model=\"{html.escape(name)}\">"
            f"{'צדק' if sample['predictions'][name] == sample['actual'] else 'טעה'}</td>"
            for name in report["models"]
        )
        + "</tr>"
        for index, sample in enumerate(report["samples"], start=1)
    )

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    page = f"""<!doctype html>
<html lang="he" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>M3 — מודל הצלחה בלמידה</title>
<style>
:root{{color-scheme:light;--ink:#172b4d;--blue:#dcebf4;--line:#c8d5df;--accent:#176b87;--muted:#526579}}
*{{box-sizing:border-box}}body{{margin:0;background:#f4f7fa;color:var(--ink);font:16px/1.65 system-ui,"Segoe UI",sans-serif}}
main{{max-width:1120px;margin:0 auto;padding:32px 20px 60px}}h1,h2{{line-height:1.25}}h1{{font-size:2rem;margin:0 0 8px}}h2{{margin:32px 0 12px;border-bottom:3px solid var(--blue);padding-bottom:8px}}
p{{margin:8px 0}}.lead,.card{{background:white;border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin:16px 0}}
.note{{color:var(--muted)}}.table-wrap{{overflow-x:auto;background:white;border:1px solid var(--line);border-radius:10px}}
table{{border-collapse:collapse;width:100%;min-width:780px}}th,td{{padding:10px 12px;text-align:right;border-bottom:1px solid var(--line);vertical-align:top}}
thead{{background:var(--blue)}}tbody tr:last-child td,tbody tr:last-child th{{border-bottom:0}}.team-space{{min-height:110px;border:2px dashed #9aabba;border-radius:8px;padding:14px;color:var(--muted);background:#fff}}
select{{font:inherit;padding:8px 12px;border:1px solid var(--line);border-radius:6px;background:#fff}}.badge{{display:inline-block;background:var(--blue);padding:2px 9px;border-radius:14px}}
footer{{margin-top:32px;border-top:1px solid var(--line);padding-top:12px;color:var(--muted);font-size:.9rem}}
@media(max-width:600px){{main{{padding:20px 12px}}h1{{font-size:1.55rem}}}}
</style>
</head>
<body>
<main>
<h1>M3 · האם היסטוריית התרגול עוזרת לחזות תשובה נכונה?</h1>
<p class="note">בדיקת פיתוח על נתוני ASSISTments במתמטיקה באנגלית. התוצאות אינן מדד לביצועי Conquest.</p>
<section class="lead">
<strong>מה נבדק?</strong>
<p>האם תלמיד יענה נכון בניסיון הבא בנושא (1 = נכון, 0 = שגוי), לפי מספר הניסיונות הקודמים והדיוק הקודם שלו בנושא.</p>
<p>הנתונים חולקו פעם אחת לפי תלמיד: {report['train_rows']:,} שורות אימון ו-{report['test_rows']:,} שורות test; {report['train_students']:,} תלמידים באימון ו-{report['test_students']:,} תלמידים ב-test. אין תלמיד שמופיע בשני הצדדים.</p>
<p>כל המדדים בטבלה הם על אותו test בלבד, מלבד העמודה המסומנת Recall באימון. המודל לא מקבל מזהה תלמיד כ-feature.</p>
</section>
<h2>השוואה על test</h2>
<p class="note">פספוס = תשובה שהייתה נכונה אך נחזתה כשגויה (FN). התראת שווא = תשובה שגויה שנחזתה כנכונה (FP).</p>
<p>Baseline מנבא תמיד את המחלקה הנפוצה ב-train. הכלל הפשוט מנבא את אותה מחלקה כשאין היסטוריה; אם יש היסטוריה, הוא מנבא ״נכון״ רק כשהדיוק הקודם בנושא הוא לפחות 60%. הכלל נקבע מראש ולא כוונן לפי test.</p>
<div class="table-wrap"><table>
<thead><tr><th>כלל / מודל</th><th>פספוסים (FN)</th><th>התראות שווא (FP)</th><th>Accuracy · test</th><th>Recall · test</th><th>Precision · test</th><th>Recall · train</th><th>פער Recall · נק׳ אחוז</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table></div>
<section class="card"><strong>איך לפרש את שתי הטעויות?</strong>
<p>בהתאמת קושי, פספוס עלול להמעיט ביכולת ולהציע שאלה קלה מדי; התראת שווא עלולה להפריז ביכולת ולהציע שאלה קשה מדי. הצוות צריך לקבוע איזו טעות יקרה יותר למוצר, לבדוק שגם השנייה אינה גבוהה מדי, ולנמק את בחירתו.</p>
</section>
<h2>בחירת הצוות והנימוק</h2>
<section class="team-space"><strong>השלימו אתם לפני פרסום:</strong> כתבו כאן איזה מודל/כלל בחרתם ולמה, לפי מחיר הטעויות. אל תבחרו רק לפי Accuracy.</section>
<h2>30 דוגמאות אקראיות מתוך test</h2>
<p>הדגימה נבחרה בקוד עם seed קבוע {report['random_seed']}; {html.escape(report['sampling_method'])}. לא מוצגים מזהי תלמיד או פרטים אישיים. בחרו מודל כדי לראות את התחזית שלו לכל שורה:</p>
<label for="model-choice">כלל/מודל להצגת 30 השורות: </label>
<select id="model-choice"><option value="">הצג את כל המודלים והכללים</option>{''.join(f'<option value="{html.escape(name)}">{html.escape(name)}</option>' for name in report["models"])}</select>
<div class="table-wrap" style="margin-top:12px"><table id="samples">
<thead><tr><th>#</th><th>תשובות קודמות בנושא</th><th>דיוק קודם</th><th>בפועל</th>{''.join(f'<th class="model-heading" data-model="{html.escape(name)}">{html.escape(name)} · תחזית</th><th class="model-heading" data-model="{html.escape(name)}">תוצאה</th>' for name in report["models"])}</tr></thead>
<tbody>{sample_table}</tbody></table></div>
<p id="sample-count" class="badge"></p>
<p class="note">המספרים שמוצגים ליד 30 השורות הם תת-מדגם; בטבלת ההשוואה למעלה מופיעים המדדים על כל ה-test. כתבו כאן את ההסבר שלכם לפער ולשורה אחת שבה המודל טעה:</p>
<section class="team-space">הצוות ישלים את ההסבר אחרי בחירת המודל וקריאת הדוגמאות.</section>
<h2>בדיקה כנה: התאמת יתר ודליפת מידע</h2>
<p>Recall האימון מוצג לצד Recall ה-test לכל מודל; פער גדול ביניהם עשוי להעיד על התאמת יתר (overfitting), ולכן יש לבחון את ההכללה לפי test ולא לפי train. הפערים שנמדדו כאן: {', '.join(f"{html.escape(name)} {report['results'][name]['recall_gap_pp']:.1f}" for name in report['models'])} נקודות אחוז (train פחות test).</p>
<p>דליפת מידע נמנעה בכך ש-`hint_count`, `attempt_count` וזמן התגובה של התשובה הנוכחית אינם קלט, כי הם אינם ידועים ברגע החיזוי.</p>
<p class="note">הקלטים הם היסטוריית אותו נושא בלבד. ASSISTments אינו מייצג את שאלות Conquest; מספרים אלה הם פיתוח ולא הבטחה לדיוק במשחק. מקור הנתונים: <a href="https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/skill-builder-data-2009-2010">ASSISTments 2009–2010 Skill Builder</a>.</p>
<footer>העמוד סטטי: האימון והחיזוי נעשו מראש במחברת; הדפדפן אינו טוען נתונים אישיים ואינו מריץ מודל.</footer>
</main>
<script>
const report={safe_report};
const choice=document.getElementById("model-choice");
function updateSamples(){{
 const model=choice.value;
 document.querySelectorAll(".model-heading,.model-prediction,.model-check").forEach((cell)=>{{
  cell.style.display=(!model||cell.dataset.model===model)?"":"none";
 }});
 if(!model){{
  const counts=report.models.map((name)=>{{
   const correct=report.samples.filter((sample)=>sample.predictions[name]===sample.actual).length;
   return name+": "+correct+"/"+report.samples.length;
  }});
  document.getElementById("sample-count").textContent="נכונות במדגם: "+counts.join(" · ");
  return;
 }}
 const correct=report.samples.filter((sample)=>sample.predictions[model]===sample.actual).length;
 const full=report.results[model];
 document.getElementById("sample-count").textContent="צדק ב-"+correct+" מתוך "+report.samples.length+" בדוגמאות; על כל ה-test: "+(full.accuracy*100).toFixed(1)+"% accuracy.";
}}
choice.addEventListener("change",updateSamples);updateSamples();
</script>
</body>
</html>"""
    path.write_text(page, encoding="utf-8")
    return path


def run(data_path=DATA_PATH, page_path=PAGE_PATH):
    data = pd.read_csv(data_path, low_memory=False)
    report = evaluate(data)
    build_html(report, page_path)
    return report


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, ensure_ascii=True, indent=2))
    print("Static page saved: docs/index.html")
