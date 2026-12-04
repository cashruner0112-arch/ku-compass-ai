#!/usr/bin/env python3
"""
건국대학교 종합강의시간표 엑셀(CSV/TSV) -> timetable_live.json 변환기
사용법:
  1. 건국대 학사정보시스템 > 종합강의시간표조회 > 엑셀 다운로드 후 CSV(UTF-8 또는 CP949)로 저장
  2. python3 scripts/convert_timetable.py konkuk_2026_2.csv --semester 2026-2
  3. 생성된 timetable_live.json을 GitHub 저장소 루트에 업로드하면 웹 앱에 실제 분반 시간이 자동 반영됩니다.
"""
import argparse
import csv
import datetime
import json
import re
import sys

KST = datetime.timezone(datetime.timedelta(hours=9))

# 건국대 강의요시 파서: "월04-06, 수04-06(공A201)", "화11~16", "목07,08,09" 등 모두 지원
DAY_BLOCK_RE = re.compile(
    r"([월화수목금토])\s*([0-9]{1,2}(?:\s*[-~]\s*[0-9]{1,2}|(?:\s*,\s*[0-9]{1,2})+)?)(?:\(([^)]*)\))?"
)


def parse_konkuk_time_str(raw: str):
    """Parse Konkuk 30-min lecture schedule string into (slots, room)."""
    slots_map = {}
    room = ""
    for m in DAY_BLOCK_RE.finditer(raw or ""):
        day, spec, rm = m.group(1), m.group(2), m.group(3)
        if day == "토":
            continue
        if rm and not room:
            room = rm.strip()
        periods = []
        if "-" in spec or "~" in spec:
            parts = re.split(r"[-~]", spec)
            if len(parts) == 2:
                p1, p2 = int(parts[0].strip()), int(parts[1].strip())
                periods = list(range(max(1, p1), min(18, p2) + 1))
        elif "," in spec:
            periods = [int(x.strip()) for x in spec.split(",") if x.strip().isdigit() and 1 <= int(x.strip()) <= 18]
        elif spec.strip().isdigit():
            p = int(spec.strip())
            if 1 <= p <= 18:
                periods = [p]
        if periods:
            slots_map.setdefault(day, set()).update(periods)
    slots = [{"day": d, "periods": sorted(ps)} for d, ps in slots_map.items()]
    return slots, room


def pick_col(row: dict, candidates):
    for key in candidates:
        for rk in row.keys():
            if rk and key in rk.replace(" ", ""):
                val = (row[rk] or "").strip()
                if val:
                    return val
    return ""


def normalize_category(raw_cat: str) -> str:
    if not raw_cat:
        return "전선"
    for k in ("전필", "전선", "기교", "심교", "지필", "반교"):
        if k in raw_cat:
            return "지교(MSC)" if k == "반교" else k
    if "지교" in raw_cat:
        return "지교(MSC)"
    return raw_cat[:4]


def read_rows(csv_path: str):
    for enc in ("utf-8-sig", "cp949", "euc-kr"):
        try:
            with open(csv_path, "r", encoding=enc, newline="") as f:
                sample = f.read(2048)
                f.seek(0)
                delim = "\t" if sample.count("\t") > sample.count(",") else ","
                return list(csv.DictReader(f, delimiter=delim))
        except UnicodeDecodeError:
            continue
    raise RuntimeError("CSV 파일 인코딩(UTF-8/CP949)을 읽을 수 없습니다.")


def convert_csv_to_json(csv_path: str, semester: str, out_path: str):
    rows = read_rows(csv_path)
    courses = []
    seen = set()

    for row in rows:
        name = pick_col(row, ["교과목명", "과목명"])
        time_str = pick_col(row, ["강의요시", "강의시간", "시간표", "요일/교시"])
        if not name or not time_str:
            continue
        slots, room_inline = parse_konkuk_time_str(time_str)
        if not slots:
            continue

        code = pick_col(row, ["학수번호", "과목번호", "강좌번호"])
        dept_name = pick_col(row, ["개설학과", "개설전공", "학과", "학부"])
        cat = normalize_category(pick_col(row, ["이수구분", "구분"]))
        cred_s = pick_col(row, ["학점"])
        year_s = pick_col(row, ["학년", "대상학년"])
        room = pick_col(row, ["강의실"]) or room_inline
        prof = pick_col(row, ["담당교수", "교강사", "교수명"])
        lang = pick_col(row, ["원어강의", "영어", "강의언어"])

        cred_m = re.search(r"\d+", cred_s)
        year_m = re.search(r"[1-4]", year_s)
        credits = int(cred_m.group(0)) if cred_m else 3
        year = int(year_m.group(0)) if year_m else 1
        is_eng = ("영어" in lang) or ("eng" in lang.lower()) or ("(eng)" in name.lower())

        dedup_key = (dept_name, code or name, json.dumps(slots, ensure_ascii=False))
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        courses.append({
            "code": code or f"KU-{len(courses)+1:04d}",
            "name": name,
            "deptName": dept_name,
            "category": cat,
            "credits": credits,
            "year": year,
            "slots": slots,
            "room": room,
            "professor": prof,
            "isEng": is_eng,
        })

    payload = {
        "semester": semester,
        "updated_at": datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
        "count": len(courses),
        "courses": courses,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Converted {len(courses)} courses -> {out_path}")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="건국대 종합강의시간표 CSV -> timetable_live.json 변환")
    parser.add_argument("csv_path", help="종합강의시간표 CSV/TSV 파일 경로")
    parser.add_argument("--semester", default="2026-2", help="학기 표기 (예: 2026-2, 2027-1)")
    parser.add_argument("--out", default="timetable_live.json", help="출력 JSON 경로")
    args = parser.parse_args()
    convert_csv_to_json(args.csv_path, args.semester, args.out)
