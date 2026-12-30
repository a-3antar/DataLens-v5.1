"""
clean_rag_index.py — تنظيف فهرس RAG لمشروع DataLens (rag.db أو تصدير rag.csv).

  python clean_rag_index.py <path>            # تقرير فقط، لا يكتب شيئاً
  python clean_rag_index.py <path> --apply    # نسخة احتياطية ثم تنظيف

لا يحذف إلا التكرارات. الأمثلة المشبوهة تتحول إلى kind='example_quarantine'
فلا يقرؤها retrieve (يقرأ kind='example' فقط) ويبقى متجهها كما هو.
المتجهات تُحسب للأمثلة الجديدة فقط: متجه المثال القديم يعتمد على text وحده ولا يتغير.
"""
import argparse, base64, hashlib, json, re, shutil, sqlite3, sys, time
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

MODEL = "st:intfloat/multilingual-e5-small"
DIM = 384
COLS = ["kind", "scope", "table_alias", "column_name", "ref", "text", "vector",
        "dim", "model", "signature", "payload", "updated_at"]
CUSTOMERS = ("ايديال", "الامل", "روفا", "روكسي", "روكا")

J = ('WITH p AS (SELECT "رقم_امر_الشغل", "الكود", MEDIAN("سعر_القطعه") AS "السعر" '
     'FROM prices GROUP BY "رقم_امر_الشغل", "الكود") ')
ON = (' FROM production_record r INNER JOIN p ON r."رقم_امر_الشغل" = p."رقم_امر_الشغل" '
      'AND r."كود_المنتج" = p."الكود"')
NEW = [
    ("ما إجمالي قيمة الإنتاج السليم؟", "total",
     J + 'SELECT SUM(r."السليم" * p."السعر") AS "قيمة_السليم"' + ON),
    ("قيمة الإنتاج السليم لكل خط", "line",
     J + 'SELECT r."الخط", SUM(r."السليم" * p."السعر") AS "قيمة_السليم"' + ON +
     ' GROUP BY r."الخط" ORDER BY "قيمة_السليم" DESC'),
    ("قيمة أوامر الشغل حسب الحالة", "status",
     J + 'SELECT r."الحاله", SUM(r."الكميه_المطلوبه" * p."السعر") AS "قيمة_المطلوب", '
     'COUNT(DISTINCT r."رقم_امر_الشغل") AS "عدد_الأوامر"' + ON + ' GROUP BY r."الحاله"'),
    ("المنتجات مرتبة بقيمة السليم", "product",
     J + 'SELECT r."اسم_المنتج", SUM(r."السليم" * p."السعر") AS "قيمة_السليم"' + ON +
     ' GROUP BY r."اسم_المنتج" ORDER BY "قيمة_السليم" DESC'),
    ("سعر القطعة لكل منتج", "price",
     'SELECT "الكود", MEDIAN("سعر_القطعه") AS "وسيط_السعر" FROM prices GROUP BY "الكود"'),
]


def flat(s):
    return " ".join(str(s).split())


def fingerprint(sql):            # نفس rag_index._sql_fingerprint
    return hashlib.sha1(flat(sql).lower().encode("utf-8")).hexdigest()


def reasons(p):
    """أسباب عزل المثال (قائمة فارغة = سليم)."""
    q, sql = flat(p.get("question", "")), flat(p.get("sql", ""))
    s = sql.replace('"', "")
    s = re.sub(r"\b(production_record|t1|pr|p|r)\.", "", s)
    out = []
    if p.get("source") == "chat" or re.search(r"الجدول السابق|الاجابة السابقة|لكل منهم|^احذف", q):
        out.append("follow_up")
    if re.search(r"\bAS (current_value|actual_value)\b", s, re.I):
        out.append("gauge_shape")          # شكل خلية مؤشر، لا يصلح لمحادثة
    if re.search(r"SUM\(الكميه_المطلوبه\) AS (الكمية المتبقية)", s):
        out.append("remaining_without_good")
    if re.search(r"الكميه_المطلوبه\s*-\s*خطة_الشهر", s):
        out.append("wrong_plan_remaining")
    if re.search(r"SUM\(وزن_المنتج\)", s):
        out.append("weight_without_quantity")
    if "'تم'" in sql:
        out.append("bad_status_value")
    if re.search(r"JOIN prices", s, re.I) and not re.search(r"كود_المنتج\s*=\s*(\w+\.)?الكود", s):
        out.append("join_missing_code")
    if re.search(r"العميل\s*(=|IN|I?LIKE)", s, re.I):
        named = [c for c in CUSTOMERS if c in q]
        if not named:
            out.append("unrequested_filter")
        elif len(named) > 1 and not re.search(r" IN \(| OR ", sql):
            out.append("missing_customer")
    return out


def warnings(sql):
    s = sql.replace('"', "")
    w = []
    if re.search(r"EXTRACT\(MONTH FROM \w*\.?التاريخ\)\s*=\s*\d", s) and "YEAR" not in s:
        w.append("month_without_year")
    if re.search(r"format\(", s, re.I):
        w.append("formatted_as_text")
    return w


def topic(sql):
    group = re.search(r"GROUP BY(.*?)(ORDER BY|HAVING|$)", flat(sql), re.I)
    g = group.group(1) if group else ""
    if "prices" in sql:
        return "price"
    for key, name in (("الخط", "line"), ("الحاله", "status"), ("المنتج", "product"),
                      ("العميل", "customer"), ("التاريخ", "time")):
        if key in g:
            return name
    return "total" if not g else "other"


def load(path):
    if path.suffix == ".csv":
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    else:
        with sqlite3.connect(path) as c:
            df = pd.read_sql("SELECT * FROM rag_index", c)
    missing = set(COLS) - set(df.columns)
    if missing:
        sys.exit(f"أعمدة ناقصة: {missing}")
    return df[COLS].copy()


def schema_from(df):
    schema = {}
    for raw in df.loc[df.kind.str.startswith("example"), "payload"]:
        for table, cols in json.loads(raw)["columns"].items():
            schema.setdefault(table, {}).update(cols)
    return schema


def embed(texts):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        sys.exit("مكتبة sentence-transformers غير مثبتة في هذه البيئة")
    model = SentenceTransformer(MODEL.split(":", 1)[1], device="cpu")
    vecs = model.encode(["query: " + t for t in texts], normalize_embeddings=True,
                        convert_to_numpy=True).astype("float32")
    assert vecs.shape == (len(texts), DIM), vecs.shape
    return vecs


def new_rows(df, schema, is_csv):
    try:                                   # داخل جذر المشروع: نفس ref الذي يحسبه التطبيق
        from core.value_resolver import normalize_text
    except ImportError:
        normalize_text = flat
    have = set(df.loc[df.kind == "example", "signature"])
    items = [(q, t, sql) for q, t, sql in NEW if fingerprint(sql) not in have]
    if not items:
        return []
    clean = [flat(q).strip(" ،,-/:؛;") for q, _, _ in items]
    rows = []
    for (q, t, sql), text, v in zip(items, clean, embed(clean)):
        fp = fingerprint(sql)
        tables = [n for n in ("production_record", "prices") if re.search(rf"\b{n}\b", sql)]
        cols = {n: {c: ty for c, ty in schema[n].items() if f'"{c}"' in sql} for n in tables}
        payload = {"question": q, "sql": sql, "tables": tables, "columns": cols,
                   "string_literals": [], "other_literals": 0, "has_limit": False,
                   "source": "curated", "topic": t}
        blob = v.tobytes()
        rows.append({
            "kind": "example", "scope": "", "table_alias": "", "column_name": "",
            "ref": hashlib.sha1((fp + "|" + normalize_text(text)).encode()).hexdigest()[:24],
            "text": text, "vector": base64.b64encode(blob).decode() if is_csv else blob,
            "dim": DIM, "model": MODEL, "signature": fp,
            "payload": json.dumps(payload, ensure_ascii=False), "updated_at": time.time()})
    return rows


def clean(df):
    log, drop = [], []
    info = {}
    for i, row in df[df.kind == "example"].iterrows():
        p = json.loads(row.payload)
        sql = re.sub(r'COUNT\(\s*"رقم_امر_الشغل"\s*\)', 'COUNT(DISTINCT "رقم_امر_الشغل")', p["sql"])
        if sql != p["sql"]:
            log.append(("fixed_count", p["question"]))
            p["sql"] = sql
            df.at[i, "signature"] = fingerprint(sql)
        p["topic"] = topic(p["sql"])
        why = reasons(p)
        if why:
            p["quarantine_reason"] = why
            df.at[i, "kind"] = "example_quarantine"
            log.append(("+".join(why), p["question"]))
        else:
            used = sum(len(c) for c in p["columns"].values())
            info[i] = (flat(row.text).casefold(), used, float(row.updated_at))
            for w in warnings(p["sql"]):
                log.append(("warning:" + w, p["question"]))
        df.at[i, "payload"] = json.dumps(p, ensure_ascii=False)

    # التكرار بين السليمة فقط: الأكثر أعمدةً ثم الأحدث
    questions, sigs = set(), set()
    for i in sorted(info, key=lambda i: (-info[i][1], -info[i][2])):
        q, sig = info[i][0], df.at[i, "signature"]
        if q in questions or sig in sigs:
            drop.append(i)
            log.append(("duplicate_removed", json.loads(df.at[i, "payload"])["question"]))
        questions.add(q)
        sigs.add(sig)
    return df.drop(index=drop), log


def validate(df, schema):
    con = duckdb.connect()
    for table, cols in schema.items():
        con.execute(f'CREATE TABLE {table} (' + ", ".join(f'"{c}" {t}' for c, t in cols.items()) + ")")
    errors, ex = [], df[df.kind == "example"]
    for _, row in ex.iterrows():
        p = json.loads(row.payload)
        if "`" in p["sql"]:
            errors.append(("backtick", p["question"]))
        try:                               # EXPLAIN يكشف الأعمدة والجداول غير الموجودة
            con.execute("EXPLAIN " + p["sql"])
        except Exception as e:
            errors.append((str(e).splitlines()[0], p["question"]))
        if row.signature != fingerprint(p["sql"]):
            errors.append(("stale_signature", p["question"]))
    errors += [("duplicate_signature", s) for s in ex.signature[ex.signature.duplicated()]]
    return errors


def size(df):
    ex = df[df.kind == "example"]
    n = [len(p["question"]) + len(p["sql"]) for p in map(json.loads, ex.payload)]
    return len(ex), round(sum(n) / max(len(n), 1)), max(n, default=0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    if not a.path.exists():
        sys.exit("الملف غير موجود")
    is_csv = a.path.suffix == ".csv"
    df = load(a.path)
    schema, before = schema_from(df), size(df)
    out, log = clean(df.copy())
    for kind, q in log:
        print(f"{kind:40} {flat(q)[:70]}")
    print(f"\n(أمثلة فعالة، متوسط الأحرف، الأقصى)  قبل={before}  بعد التنظيف={size(out)}")
    errors = validate(out, schema)
    print("أخطاء التحقق:", errors or "لا يوجد")
    if not a.apply:
        print("\nتشغيل تجريبي: لم يُكتب شيء. أضف --apply للتنفيذ.")
        return 0

    backup = a.path.with_name(f"{a.path.stem}.backup_{datetime.now():%Y%m%d_%H%M%S}{a.path.suffix}")
    if is_csv:
        shutil.copy2(a.path, backup)
    else:                                  # backup API يشمل محتوى WAL
        src, dst = sqlite3.connect(a.path), sqlite3.connect(backup)
        src.backup(dst)
        src.close(); dst.close()
    print("النسخة الاحتياطية:", backup)

    added = new_rows(out, schema, is_csv)
    if added:
        out = pd.concat([out, pd.DataFrame(added)], ignore_index=True)
    errors = validate(out, schema)
    if errors:
        sys.exit(f"أُلغيت الكتابة، أخطاء تحقق: {errors}")
    if is_csv:
        out.to_csv(a.path, index=False, encoding="utf-8")
    else:
        with sqlite3.connect(a.path) as c:   # معاملة واحدة: كل شيء أو لا شيء
            c.execute("DELETE FROM rag_index")
            c.executemany(f"INSERT INTO rag_index ({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))})",
                          out.astype(object).values.tolist())
    print(f"تم: أُضيف {len(added)} أمثلة، والأمثلة الفعالة الآن {size(out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
