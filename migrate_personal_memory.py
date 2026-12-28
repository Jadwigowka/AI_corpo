#!/usr/bin/env python3
"""Przenosi pamięci pracowników do personal_memory/<AGENT_ID>/ w jednym commicie.

Domyślnie działa w trybie podglądu. Wykonanie wymaga jawnego --apply.
Wymagane zmienne: GITHUB_TOKEN; opcjonalne: GITHUB_REPOSITORY, GITHUB_BRANCH.
"""
from __future__ import annotations
import argparse, json, os, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path
API="https://api.github.com"

def load_env_file():
    env_path=Path(__file__).resolve().parent/".env"
    if not env_path.exists(): return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line=raw.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        key,value=line.split("=",1)
        key=key.strip(); value=value.strip().strip('"').strip("'")
        if key and key not in os.environ: os.environ[key]=value

def request(token, method, url, payload=None):
    data=None if payload is None else json.dumps(payload).encode("utf-8")
    req=urllib.request.Request(url if url.startswith("https://") else API+url,data=data,headers={
        "Authorization":f"Bearer {token}","Accept":"application/vnd.github+json",
        "X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json",
        "User-Agent":"AI-corpo-personal-memory-migration"},method=method)
    try:
        with urllib.request.urlopen(req,timeout=45) as response:
            raw=response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        detail=error.read().decode("utf-8",errors="replace")
        raise RuntimeError(f"GitHub API HTTP {error.code}: {detail[:1000]}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Nie udało się połączyć z GitHub API: {error.reason}") from error

def main():
    load_env_file()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true",help="wykonaj migrację; bez tego tylko pokaż plan")
    args=parser.parse_args()
    token=os.getenv("GITHUB_TOKEN","").strip()
    repo=os.getenv("GITHUB_REPOSITORY","Jadwigowka/AI_corpo").strip()
    branch=os.getenv("GITHUB_BRANCH","main").strip()
    if not token: raise RuntimeError("Brak GITHUB_TOKEN w środowisku.")
    if "/" not in repo: raise RuntimeError("GITHUB_REPOSITORY musi mieć format owner/repo.")
    base=f"/repos/{repo}"; branch_q=urllib.parse.quote(branch,safe="")
    ref=request(token,"GET",f"{base}/git/ref/heads/{branch_q}")
    parent_sha=ref["object"]["sha"]
    parent=request(token,"GET",f"{base}/git/commits/{parent_sha}")
    base_tree_sha=parent["tree"]["sha"]
    tree=request(token,"GET",f"{base}/git/trees/{base_tree_sha}?recursive=1")
    if tree.get("truncated"): raise RuntimeError("GitHub zwrócił niepełne drzewo; migracja przerwana.")
    prefix="personal_memory/AI-CORPO-000/"
    existing={x["path"]:x for x in tree.get("tree",[]) if x.get("type")=="blob"}
    moves=[]
    for old,item in sorted(existing.items()):
        if not old.startswith(prefix): continue
        suffix=old[len(prefix):]
        if suffix.startswith("pracownik-"):
            folder,sep,rest=suffix.partition("/")
            agent_id=folder[len("pracownik-"):]
            if not agent_id or not sep or not rest: raise RuntimeError(f"Nieoczekiwana ścieżka: {old}")
            new=f"personal_memory/{agent_id}/{rest}"
        elif suffix=="SZABLON.md": new="personal_memory/SZABLON.md"
        elif suffix=="README.md": new="personal_memory/ORGANIZATION_CONTEXT_AI-CORPO-000.md"
        else: new=f"personal_memory/legacy/AI-CORPO-000/{suffix}"
        target=existing.get(new)
        if target and target.get("sha")!=item.get("sha") and suffix!="SZABLON.md": raise RuntimeError(f"Kolizja pliku docelowego: {new}")
        moves.append((old,new,item))
    if not moves:
        print("Nie znaleziono plików do migracji; struktura może być już przeniesiona.")
        return 0
    print(f"Pliki do przeniesienia: {len(moves)}")
    for old,new,_ in moves[:30]: print(f"{old} -> {new}")
    if len(moves)>30: print(f"... oraz {len(moves)-30} kolejnych plików.")
    if not args.apply:
        print("\nTryb podglądu. Aby wykonać jeden atomowy commit, uruchom ponownie z --apply.")
        return 0
    entries=[]
    for old,new,item in moves:
        if existing.get(new) is None:
            entries.append({"path":new,"mode":item.get("mode","100644"),"type":"blob","sha":item["sha"]})
        entries.append({"path":old,"mode":item.get("mode","100644"),"type":"blob","sha":None})
    new_tree=request(token,"POST",f"{base}/git/trees",{"base_tree":base_tree_sha,"tree":entries})
    commit=request(token,"POST",f"{base}/git/commits",{
        "message":"Refactor personal memory: use agent IDs instead of organization folders",
        "tree":new_tree["sha"],"parents":[parent_sha]})
    latest=request(token,"GET",f"{base}/git/ref/heads/{branch_q}")
    if latest["object"]["sha"]!=parent_sha:
        raise RuntimeError("Gałąź zmieniła się podczas migracji. Commit nie został opublikowany; odśwież stan i ponów podgląd.")
    request(token,"PATCH",f"{base}/git/refs/heads/{branch_q}",{"sha":commit["sha"],"force":False})
    print(f"Zakończono. Przeniesiono {len(moves)} plików w commicie {commit['sha']}.")
    return 0

if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as exc:
        print(f"MIGRACJA NIEZAKOŃCZONA: {exc}",file=sys.stderr)
        raise SystemExit(1)
