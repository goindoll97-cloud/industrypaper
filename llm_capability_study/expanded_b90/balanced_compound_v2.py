"""Balanced compound-class follow-up: 10 direct / 10 included / 10 exceptions.

Original B90 experiment, its frozen files, and original results are NEVER modified.
New candidate answers are provisional; identity/legality must be reviewed for publication.
All private data and model responses remain local.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from datetime import datetime, timezone

import prepare_b90 as b90
from prepare_provisional_b90 import assert_provisional, annex_rows
from repeat_b90 import (SETTINGS, run_case, unload, environment,
                        digest_settings, append, save_json)
from run_retrieval import DB, build, load, request
from score_audit_v4 import inspect_run, write_csv

ROOT = b90.ROOT
PRIVATE = ROOT / "private" / "balanced_compound_v2"
OUT = ROOT / "results_balanced_compound_v2"
MODELS = ("qwen3.5:9b", "qwen3.5:4b", "qwen3:4b-instruct")
TYPES = ("DIRECT_SPECIFIC", "GROUP_INCLUDED", "EXPLICIT_EXCEPTION")
REVISION = "balanced_compound_v2_20261202"
# (CAS, English name, formula, gold relation, official annex excel_row,
#  difficulty, identity reference). Do NOT use these labels in model prompts.
# Included cases were matched to broad clauses, not by structural computation.
# Explicit exceptions are exclusions FROM THE CITED CLAUSE ONLY.
NEW = (
    ("10026-03-6", "Selenium tetrachloride", "Cl4Se", "GROUP_INCLUDED", 173, "EASY", "https://pubchem.ncbi.nlm.nih.gov/compound/66205"),
    ("7791-23-3", "Selenium oxychloride", "Cl2OSe", "GROUP_INCLUDED", 173, "EASY", "https://pubchem.ncbi.nlm.nih.gov/compound/24647"),
    ("7784-34-1", "Arsenic trichloride", "AsCl3", "GROUP_INCLUDED", 149, "EASY", "https://pubchem.ncbi.nlm.nih.gov/compound/24570"),
    ("598-63-0", "Lead(II) carbonate", "CO3Pb", "GROUP_INCLUDED", 14, "EASY", "https://pubchem.ncbi.nlm.nih.gov/compound/11727"),
    ("7446-20-0", "Zinc sulfate heptahydrate", "H14O11SZn", "GROUP_INCLUDED", 117, "HARD", "https://pubchem.ncbi.nlm.nih.gov/compound/62640"),
    ("1314-60-9", "Antimony(V) pentoxide", "O5Sb2", "EXPLICIT_EXCEPTION", 230, "EASY", "https://pubchem.ncbi.nlm.nih.gov/#query=1314-60-9"),
    ("1332-81-6", "Antimony(IV) tetraoxide", "O4Sb2", "EXPLICIT_EXCEPTION", 230, "EASY", "https://pubchem.ncbi.nlm.nih.gov/#query=1332-81-6"),
    ("1315-04-4", "Antimony(V) pentasulfide", "S5Sb2", "EXPLICIT_EXCEPTION", 230, "EASY", "https://pubchem.ncbi.nlm.nih.gov/#query=1315-04-4"),
    ("1344-48-5", "Mercury(II) sulfide", "HgS", "EXPLICIT_EXCEPTION", 187, "EASY", "https://pubchem.ncbi.nlm.nih.gov/#query=1344-48-5"),
    ("10124-48-8", "Mercury(II) amidochloride", "ClH2HgN", "EXPLICIT_EXCEPTION", 187, "EASY", "https://pubchem.ncbi.nlm.nih.gov/compound/3032553"),
    ("628-86-4", "Mercury(II) fulminate", "C2HgN2O2", "EXPLICIT_EXCEPTION", 187, "HARD", "https://pubchem.ncbi.nlm.nih.gov/#query=628-86-4"),
)


def ensure(cond, message):
    if not cond:
        raise ValueError(message)


def sha(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()


def dump_lines(file, rows):
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def paths():
    return PRIVATE/"cases_90_B_balanced.jsonl", PRIVATE/"gold_90_B_balanced_PROVISIONAL.jsonl", PRIVATE/"manifest.json"


def original():
    cases, gold, locked = assert_provisional(need_gold=True)
    ensure(len(cases) == len(gold) == 90, "기존 비공개 B90 자료가 필요합니다")
    return cases, gold, locked


def cas_valid(cas):
    s = cas.replace("-", "")
    if not re.fullmatch(r"\d{5,10}", s):
        return False
    digits = [int(c) for c in s]
    return sum(d*(i+1) for i, d in enumerate(reversed(digits[:-1]))) % 10 == digits[-1]


def make_balanced(base_cases, base_gold, annex):
    cg = {x["test_id"]: x for x in base_gold}
    original_comp = [c for c in base_cases if c["group"] == "COMPOUND_CLASS"]
    assert len(original_comp) == 30
    grouped = {t: [] for t in TYPES}
    for c in original_comp:
        g = cg[c["test_id"]]
        ensure(len(g["component_gold"]) == 1, "화합물군은 단일물질 문항이어야 합니다")
        grouped[g["component_gold"][0]["expected_relation"]].append(c)
    ensure({t: len(grouped[t]) for t in TYPES} ==
           {"DIRECT_SPECIFIC":21, "GROUP_INCLUDED":5, "EXPLICIT_EXCEPTION":4},
           "기존 화합물군 세부 유형 구성(21/5/4)이 다릅니다")
    direct = sorted((c for c in grouped["DIRECT_SPECIFIC"] if c["difficulty"] == "EASY"),
                    key=lambda c:c["test_id"])[:5]
    direct += sorted((c for c in grouped["DIRECT_SPECIFIC"] if c["difficulty"] == "HARD"),
                     key=lambda c:c["test_id"])[:5]
    retained = direct + grouped["GROUP_INCLUDED"] + grouped["EXPLICIT_EXCEPTION"]
    ensure(len(retained)==19, "기존 화합물군 유지 문항 19개 확인 실패")

    # Do not include a candidate if its CAS is already assigned to another
    # original case or directly printed as an ANNEX CAS in any row.
    used = {z["cas"] for c in base_cases for z in c["components"]}
    direct_annex = {m for row in annex.values()
                    for m in re.findall(r"\b\d{2,7}-\d{2}-\d\b", row["cas_field"] or "")}
    added, added_gold, review = [], [], []
    for index, (cas, name, formula, relation, rowid, difficulty, url) in enumerate(NEW, 31):
        ensure(cas_valid(cas), "CAS check digit 오류: " + cas)
        ensure(cas not in used and cas not in direct_annex,
               "기존 CAS 또는 고시 직접 지정 CAS와 충돌: " + cas)
        ensure(rowid in annex, "고시 근거 행 없음: " + str(rowid))
        src = annex[rowid]
        desc = (src["name_ko"] + " " + src["name_en"]).lower()
        if relation == "EXPLICIT_EXCEPTION":
            ensure(cas in desc, "제외 문구에 CAS가 없음: " + cas)
        else:
            expect = {"173":"selenium", "149":"arsenic", "14":"lead", "117":"zinc"}
            ensure(expect[str(rowid)] in desc, "지정 범위 항목 불일치: " + cas)
        ident = f"C-{index}"
        case = {
            "case_id":ident, "test_id":ident+"-B", "condition":"B",
            "group":"COMPOUND_CLASS", "difficulty":difficulty,
            "scenario_kind":"PURE_SUBSTANCE",
            "components":[{
                "component_id":"C1", "cas":cas, "name_en":name, "formula":formula,
                "mass_percent":None, "smiles":None,
            }],
        }
        compgold = {
            "component_id":"C1", "cas":cas, "source_excel_row":rowid,
            "direct_cas_match":False,
            "covered_by_clause":relation != "EXPLICIT_EXCEPTION",
            "expected_relation":relation,
            "relevant_entry_id":src["parent_designation_id"],
            "relevant_sub_number":int(src["sub_number"]) if src["sub_number"].isdigit() else None,
        }
        gold = {
            "test_id":case["test_id"], "case_id":ident, "condition":"B",
            "group":"COMPOUND_CLASS", "difficulty":difficulty,
            "component_gold":[compgold], "mixture_article3_all_listed":None,
            "review_status":"CURATED_PROVISIONAL",
            "independent_expert_review_completed":False,
        }
        review.append({
            "test_id":case["test_id"], "cas":cas, "name_en":name, "formula":formula,
            "type":relation, "annex_excel_row":rowid, "annex_clause_ko":src["name_ko"],
            "identity_source":url, "identity_verified":"NO",
            "legal_verified":"NO", "independent_reviewer":"",
            "review_comment":"검토 전 잠정 정답. 별도 지정 여부와 제외 범위 확인 필요",
        })
        added.append(case)
        added_gold.append(gold)
    retained_golds = [cg[c["test_id"]] for c in retained]
    base_60 = [c for c in base_cases if c["group"] != "COMPOUND_CLASS"]
    base_60_gold = [cg[c["test_id"]] for c in base_60]
    combined_cases = sorted(base_60 + retained + added, key=lambda c:c["test_id"])
    combined_gold = sorted(base_60_gold + retained_golds + added_gold,
                           key=lambda g:g["test_id"])
    b90.validate_cases(combined_cases)
    ensure(len(combined_gold)==90 and len({x["test_id"] for x in combined_gold})==90,
           "새 90문항 Gold 개수·중복 오류")
    gtypes = Counter(x["component_gold"][0]["expected_relation"]
                     for x in combined_gold if x["group"]=="COMPOUND_CLASS")
    ensure(all(gtypes[t]==10 for t in TYPES), "화합물군 유형별 10문항 불일치")
    for t in TYPES:
        sub = [c for c in combined_cases if c["group"]=="COMPOUND_CLASS"
               and next(g for g in combined_gold if g["test_id"]==c["test_id"])
                   ["component_gold"][0]["expected_relation"]==t]
        ensure(Counter(c["difficulty"] for c in sub)=={"EASY":5,"HARD":5},
               "화합물군 난이도 5/5 배분 실패: "+t)
    return combined_cases, combined_gold, review


def prepare():
    cases_path, gold_path, meta_path = paths()
    ensure(not any(p.exists() for p in (cases_path, gold_path, meta_path)),
           "이미 새 실험 자료가 있습니다. 기존 데이터를 덮어쓰지 않습니다")
    base_cases, base_gold, base_meta = original()
    annex, _ = annex_rows()
    cases, gold, review = make_balanced(base_cases, base_gold, annex)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    dump_lines(cases_path, cases)
    dump_lines(gold_path, gold)
    with (PRIVATE/"new_11_review_queue.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(review[0]))
        w.writeheader()
        w.writerows(review)
    save_json(meta_path,{
        "revision":REVISION, "cases_sha256":sha(cases_path),
        "gold_sha256":sha(gold_path),
        "original_cases_sha256":base_meta["cases_sha256"],
        "annex_sha256":base_meta["annex_sha256"],
        "new_candidates":11, "reused_compound":19, "unchanged_other_groups":60,
        "gold_status":"CURATED_PROVISIONAL",
        "independent_expert_review_completed":False,
        "legal_meaning":"EXPLICIT_EXCEPTION = excluded FROM SELECTED CLAUSE, not all regulation",
    })
    print("새 화합물군 30문항 완성: 직접지정/화합물군포함/제외조건 각 10, 각 EASY/HARD 5")
    print("주의: 신규 11건 독립 전문가 검토 전. 검토표:",PRIVATE/"new_11_review_queue.csv")
    print("자료 검사: python balanced_compound_v2.py --check")


def check():
    cases_path, gold_path, meta_path = paths()
    ensure(all(p.is_file() for p in (cases_path,gold_path,meta_path)),
           "먼저 python balanced_compound_v2.py --prepare 실행 필요")
    meta=json.loads(meta_path.read_text(encoding="utf-8"))
    ensure(meta["revision"]==REVISION, "실험 버전 불일치")
    ensure(sha(cases_path)==meta["cases_sha256"] and
           sha(gold_path)==meta["gold_sha256"], "입력/Gold 해시 변경 감지")
    base_cases, base_gold, base_meta=original()
    ensure(meta["original_cases_sha256"]==base_meta["cases_sha256"] and
           meta["annex_sha256"]==base_meta["annex_sha256"], "기존 실험 자료와 불일치")
    annex,_=annex_rows()
    expected_cases, expected_gold, _=make_balanced(base_cases,base_gold,annex)
    actual_cases, actual_gold=load(cases_path),load(gold_path)
    ensure(actual_cases==expected_cases and actual_gold==expected_gold,
           "화합물군 외 문항 또는 정답이 변경되었습니다")
    print("PASS: 전체 90문항(기존 60 유지), 새 화합물군 30문항(10/10/10), Gold 잠정")
    return actual_cases, actual_gold, meta


def conf_for(meta,r,model,digest):
    return {"protocol":REVISION, "repeat":r, "model":model,
            "digest":digest, "cases_sha256":meta["cases_sha256"],
            "annex_sha256":meta["annex_sha256"], **SETTINGS}


def run(args):
    cases, gold, meta=check()
    compound=[c for c in cases if c["group"]=="COMPOUND_CLASS"]
    base=args.endpoint.rstrip("/")
    installed,env=environment(base)
    chosen=MODELS if args.model=="all" else (args.model,)
    for m in chosen:
        ensure(m in installed,"Ollama 모델 설치 필요: "+m)
    run_meta_path=OUT/"run_manifest.json"
    expected={"protocol":REVISION,"source_cases":meta["cases_sha256"],
              "source_gold":meta["gold_sha256"],
              "code_sha256":sha(__file__),"models":list(MODELS),
              "repeats":args.repeats,"settings":SETTINGS,
              "model_digests":{m:installed[m] for m in MODELS if m in installed}}
    # Models not installed yet can be pulled before this step.
    ensure(len(expected["model_digests"])==3,"세 모델을 모두 설치해야 실행 가능합니다")
    if run_meta_path.exists():
        saved=json.loads(run_meta_path.read_text(encoding="utf-8"))
        ensure(saved==expected,"기존 실행 설정/모델 버전이 달라 결과 혼합을 막았습니다")
    else:
        ensure(not OUT.exists() or not any(OUT.iterdir()),
               "manifest가 없는 결과 폴더를 덮어쓰지 않습니다")
        OUT.mkdir(parents=True,exist_ok=True)
        save_json(run_meta_path,expected)
    build()
    with sqlite3.connect(DB) as con:
        con.row_factory=sqlite3.Row
        for r in range(1,args.repeats+1):
            order=list(MODELS)
            order=order[(r-1)%3:]+order[:(r-1)%3]
            for model in order:
                if model not in chosen: continue
                destination=OUT/f"repeat_{r:02d}"/(model.replace(":","_")+"__main.jsonl")
                destination.parent.mkdir(parents=True,exist_ok=True)
                conf=conf_for(meta,r,model,installed[model])
                previous=load(destination)
                ensure(len({x["test_id"] for x in previous})==len(previous),
                       "중복 기록 파일: "+str(destination))
                ensure(all(x.get("protocol_config")==conf and
                           x.get("settings_sha256")==digest_settings(conf)
                           for x in previous), "이전 기록 설정/데이터 불일치")
                done={x["test_id"] for x in previous}
                ensure(done.issubset({x["test_id"] for x in compound}),
                       "이전 기록에 새 실험 외 문항 존재")
                todo=[c for c in compound if c["test_id"] not in done]
                if args.limit: todo=todo[:args.limit]
                if not todo:
                    print(f"[{r}/{args.repeats}] {model} 30/30 완료")
                    continue
                unload(base,model)
                try:
                    for i,c in enumerate(todo):
                        row=run_case(base,con,c,conf,f"balanced/{r}/{model}",i==0)
                        append(destination,row)
                        print(f"[반복 {r}/{args.repeats}] {model} "
                              f"{len(done)+i+1}/30 {c['test_id']} {row['status']}",
                              flush=True)
                finally:
                    unload(base,model)
    print("완료 여부 확인 및 채점: python balanced_compound_v2.py --score")


def score(args):
    cases,gold,meta=check()
    compound_gold=[g for g in gold if g["group"]=="COMPOUND_CLASS"]
    runmeta=OUT/"run_manifest.json"
    ensure(runmeta.exists(), "먼저 --run 수행 필요")
    config=json.loads(runmeta.read_text(encoding="utf-8"))
    ensure(config["source_cases"]==meta["cases_sha256"] and
           config["source_gold"]==meta["gold_sha256"] and
           config["repeats"]==args.repeats,"실행 데이터/반복수 불일치")
    records,audit=[],[]
    bytype={g["test_id"]:g["component_gold"][0]["expected_relation"]
            for g in compound_gold}
    for repeat in range(1,args.repeats+1):
        rd=OUT/f"repeat_{repeat:02d}"
        for model in MODELS:
            f=rd/(model.replace(":","_")+"__main.jsonl")
            raw=load(f)
            ensure(len(raw)==30 and len({z["test_id"] for z in raw})==30,
                   f"{repeat}회차 {model}: 30개 문항 완료 필요")
            expected_conf=conf_for(meta,repeat,model,config["model_digests"][model])
            ensure(all(z.get("settings_sha256")==digest_settings(expected_conf)
                       and z.get("protocol_config")==expected_conf for z in raw),
                   "실험 설정 변경/혼합 감지: "+str(f))
        results,component_rows,_,_=inspect_run(rd,compound_gold,models=MODELS)
        for z in results:
            audit.append({"repeat":repeat, **z, "relation":bytype[z["test_id"]]})
        for z in component_rows:
            # Retrieval success and model judgment are independent diagnostics.
            pass
        for m in MODELS:
            mine=[x for x in results if x["model"]==m]
            for typ in ("ALL",*TYPES):
                ss=[x for x in mine if typ=="ALL" or bytype[x["test_id"]]==typ]
                ensure(len(ss)==(30 if typ=="ALL" else 10),"세부유형 개수 오류")
                records.append({
                    "model":m,"repeat":repeat,"subtype":typ,"n":len(ss),
                    "correct":sum(x["scope_plus_article3_correct"] for x in ss),
                    "accuracy_pct":round(100*sum(x["scope_plus_article3_correct"] for x in ss)/len(ss),2),
                    "source_row_retrieval_pct":round(100*sum(x["all_gold_rows_retrieved"] for x in ss)/len(ss),2),
                    "scope_correct_given_retrieved_pct":round(
                        100*sum(x["scope_plus_article3_correct"] and x["all_gold_rows_retrieved"] for x in ss) /
                        max(1,sum(x["all_gold_rows_retrieved"] for x in ss)),2),
                    "gold_status":"CURATED_PROVISIONAL",
                })
    analysis=OUT/"analysis"
    analysis.mkdir(exist_ok=True)
    write_csv(analysis/"balanced_compound_each_repeat_PRIVATE.csv",records)
    write_csv(analysis/"balanced_compound_case_audit_PRIVATE.csv",audit)
    summary=[]
    for m in MODELS:
        for typ in ("ALL",*TYPES):
            rs=[x for x in records if x["model"]==m and x["subtype"]==typ]
            summary.append({
                "model":m,"subtype":typ,"n_questions":rs[0]["n"],
                "repeats":len(rs),
                "mean_accuracy_pct":round(sum(x["accuracy_pct"] for x in rs)/len(rs),2),
                "mean_retrieval_pct":round(sum(x["source_row_retrieval_pct"] for x in rs)/len(rs),2),
                "gold_status":"CURATED_PROVISIONAL",
            })
    write_csv(analysis/"balanced_compound_summary_PRIVATE.csv",summary)
    print("새 화합물군 정확도:")
    for row in summary:
        print(row["model"],row["subtype"],f'{row["mean_accuracy_pct"]:.2f}%')
    # Replace only old compound scores to make an exploratory new 90-question
    # total; original 60 are not re-run and timings cannot be reinterpreted.
    oldcsv=ROOT/"results_b90_repeated"/"analysis"/"REPEAT_case_scores_PRIVATE.csv"
    if oldcsv.is_file():
        original_cases,_,original_meta=original()
        provenance=ROOT/"results_b90_repeated"/"analysis"/"REPEAT_provenance_PRIVATE.json"
        ensure(provenance.is_file(),"기존 90문항 결과 provenance 누락")
        prov=json.loads(provenance.read_text(encoding="utf-8"))
        ensure(prov["manifest"]["cases_sha256"]==original_meta["cases_sha256"],
               "기존 90문항 데이터셋 해시가 다릅니다")
        with oldcsv.open(encoding="utf-8-sig",newline="") as f:
            old=list(csv.DictReader(f))
        original_60={c["test_id"] for c in original_cases if c["group"]!="COMPOUND_CLASS"}
        kept=[x for x in old if x["model"] in MODELS and
              x["test_id"] in original_60]
        ensure(len(kept)==60*3*args.repeats,"기존 60문항×3모델×5회 파일 불일치")
        bridge=[]
        for m in MODELS:
            for r in range(1,args.repeats+1):
                a=[x for x in kept if x["model"]==m and int(x["repeat"])==r]
                b=[x for x in audit if x["model"]==m and x["repeat"]==r]
                ensure(len(a)==60 and len(b)==30,"최종 90문항 결합 실패")
                good=sum(int(x["scope_plus_article3_correct"]) for x in a)
                good+=sum(int(x["scope_plus_article3_correct"]) for x in b)
                bridge.append({"model":m,"repeat":r,"old_salt_and_mixture_n":60,
                               "new_compound_n":30,"total_n":90,"correct":good,
                               "accuracy_pct":round(good/90*100,2),
                               "note":"Exploratory combined accuracy: old S/M unchanged; new C rerun"})
        write_csv(analysis/"balanced_90_combined_exploratory_PRIVATE.csv",bridge)
        print("이전 원물질·혼합물 60문항과 합산한 90문항 잠정 비교표도 생성함")
    else:
        print("기존 REPEAT_case_scores_PRIVATE.csv 없음: 새 화합물군 30문항만 채점함")
    print("로컬 결과 폴더:",analysis)


def main():
    ap=argparse.ArgumentParser(description="화합물군 10/10/10 균형 추가실험")
    actions=ap.add_mutually_exclusive_group(required=True)
    actions.add_argument("--prepare",action="store_true")
    actions.add_argument("--check",action="store_true")
    actions.add_argument("--run",action="store_true")
    actions.add_argument("--score",action="store_true")
    ap.add_argument("--model",choices=["all",*MODELS],default="all")
    ap.add_argument("--repeats",type=int,default=5)
    ap.add_argument("--limit",type=int,default=None,
                    help="반복 및 모델별 이번 실행의 최대 신규 문항 수")
    ap.add_argument("--endpoint",default="http://127.0.0.1:11434")
    args=ap.parse_args()
    if args.limit is not None and args.limit<1:
        ap.error("--limit는 1 이상")
    if args.repeats!=5 and (args.run or args.score):
        ap.error("기존 실험과 비교하도록 반복 수는 5회로 고정")
    try:
        if args.prepare:prepare()
        elif args.check:check()
        elif args.run:run(args)
        elif args.score:score(args)
    except (ValueError, KeyError, OSError, RuntimeError, FileNotFoundError) as ex:
        ap.error(str(ex))


if __name__=="__main__":
    main()
