"""Commandes d'administration.

    python -m app.cli validate-pack [chemin]   vérifie un pack (références + SymPy), sans base
    python -m app.cli load-pack [chemin]       charge ou met à jour un pack en base
    python -m app.cli reset-demo               base de démonstration complète (efface tout)
    python -m app.cli seed-demo --if-empty     idem, seulement si la base est vide (démarrage Docker)
    python -m app.cli eval-extraction [document] [--provider P] [--model M] [--strategy S] [--record] [--truth f.yaml]
                                               mesure l'extraction IA d'un cours par rapport au pack (sans base)
    python -m app.cli index-resources [--embed E] [--force]
                                               plongements des passages de cours (recherche RAG)
    python -m app.cli prepare-rephrasings [--provider P] [--model M] [--limit N]
                                               reformulations d'indices préparées par le LLM (à valider)
    python -m app.cli prepare-capsules [--provider P] [--model M] [--limit N] [--only CODE]
                                               capsules interactives préparées par le LLM (à valider)
    python -m app.cli capsules-status [--student tom]
                                               diagnostic : capsules en base, exercice conseillé à l'élève
    python -m app.cli demo-capsule [--student tom]
                                               valide la capsule de démo et amène l'élève au cas qui la déclenche
    python -m app.cli eval-retrieval [--embed E] [--k 3]
                                               mesure la recherche dans le cours du pack (sans base)
    python -m app.cli ent-demo-links           relie la démo à l'ENT simulé (UAI, classe, identifiants opaques)
    python -m app.cli xapi-backfill            déclarations xAPI des traces qui n'en ont pas encore
    python -m app.cli xapi-export [--format jsonl|bkt] [--out f]
                                               traces xAPI (JSON Lines) ou table pour pyBKT (CSV)
    python -m app.cli xapi-push                envoie les déclarations au LRS externe (XAPI_LRS_URL)
    python -m app.cli xapi-forget <identifiant>
                                               efface les déclarations xAPI d'un élève (droit à l'effacement)
    python -m app.cli eval-corpus [dossier] [--provider P] [--model M] [--strategy S] [--record] [--json f.json]
                                               lecture + extraction sur le corpus data/corpus (vérité terrain)

    P : offline (rejoue les enregistrements), ollama (modèle local), openai_compat, anthropic.
    M : remplace OLLAMA_MODEL / OPENAI_COMPAT_MODEL / le modèle Claude le temps de la commande.
    S : auto (défaut), single (un appel) ou focused (découpé par type et par morceau).
    E : ollama (bge-m3 sur OLLAMA_BASE_URL) ou lexical (sans modèle) ; défaut EMBED_PROVIDER.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from app.config import get_settings
from app.db import session_factory


def _llm_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--provider", default=None,
                   help="offline | ollama | openai_compat | anthropic (défaut : LLM_PROVIDER)")
    p.add_argument("--model", default=None, help="modèle à utiliser (ex. qwen3:4b), à la place de celui configuré")
    p.add_argument("--strategy", default=None, choices=("auto", "single", "focused"))
    p.add_argument("--record", action="store_true", help="enregistre les sorties pour les rejouer hors ligne")
    p.add_argument("--no-cache", action="store_true", help="rappelle le modèle même si la réponse est en cache")


def _progress(name: str):
    """Avancement sur la sortie d'erreur : une extraction sur CPU prend plusieurs minutes."""
    t0 = time.monotonic()

    def show(done: int, total: int) -> None:
        if total > 1 or done == 0:
            print(f"  {name} : appel {min(done + 1, total)}/{total}" if done < total
                  else f"  {name} : terminé en {time.monotonic() - t0:.0f} s", file=sys.stderr, flush=True)
    return show


def _corpus_progress():
    shows: dict[str, object] = {}

    def show(name: str, done: int, total: int) -> None:
        shows.setdefault(name, _progress(name))(done, total)  # type: ignore[operator]
    return show


def _usage_line(usages: list[dict]) -> str:
    tot: dict[str, float] = {}
    for u in usages:
        for k, v in u.items():
            tot[k] = tot.get(k, 0) + v
    line = (f"Appels : {int(tot.get('calls', 0))} dont {int(tot.get('cache_hits', 0))} servis par le cache ; "
            f"jetons envoyés {int(tot.get('tokens_in', 0))}, reçus {int(tot.get('tokens_out', 0))} "
            f"({int(tot.get('attempts', 0))} essais) ; durée {tot.get('seconds', 0):.0f} s.")
    if tot.get("thinking_chars"):
        line += (f"\nATTENTION : le modèle a renvoyé {int(tot['thinking_chars'])} caractères de réflexion malgré "
                 "think=false : vérifier la version d'Ollama et OLLAMA_THINK.")
    return line


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate-pack")
    v.add_argument("path", nargs="?")
    lp = sub.add_parser("load-pack")
    lp.add_argument("path", nargs="?")
    vc = sub.add_parser("validate-country-pack", help="valide un pack pays (code ou dossier ; défaut : tous)")
    vc.add_argument("target", nargs="?")
    sc = sub.add_parser("set-country-pack", help="choisit le pack pays d'un pays (sans code : pack générique)")
    sc.add_argument("country")
    sc.add_argument("code", nargs="?")
    sub.add_parser("reset-demo")
    sub.add_parser("demo-advice", help="prépare la démo des conseils à l'enseignant (pastille 💡)")
    sub.add_parser("demo-geometry", help="ajoute la démo de la fenêtre Figure (6e A, élève lea), sans rien effacer")
    sub.add_parser("check-exam-llm", help="vérifie que le fournisseur d'IA des annales répond (un petit appel)")
    sub.add_parser("demo-annales", help="ajoute la démo « Préparer le Brevet / le Bac » (3e B, élève noah), sans rien "
                                        "effacer")
    dm = sub.add_parser("demo-moodle", help="installe le Moodle simulé (bouton « Mon tuteur », notes, messages)")
    dm.add_argument("--tool-url", default="http://localhost:5173", help="adresse de NEORYS vue par le navigateur")
    sub.add_parser("moodle-sync", help="lit les notes de toutes les plateformes Moodle (à lancer par cron)")
    sub.add_parser("demo-moodle-quiz", help="la 3e A passe dans le Moodle simulé le dernier contrôle validé, puis "
                                            "NEORYS lit les résultats question par question")
    sub.add_parser("demo-parents", help="ajoute les parents d'Inès, de Tom et de Sami, sans rien effacer")
    sub.add_parser("demo-matieres", help="ajoute les autres matières des classes de démo, leurs profs et des notes")
    sub.add_parser("demo-absences", help="ajoute quelques absences et retards à la 3e A (après demo-parents)")
    sub.add_parser("notify-send", help="envoie les e-mails de notification en attente (à lancer par cron si besoin)")
    ts = sub.add_parser("notify-test", help="envoie un e-mail d'essai pour vérifier le serveur SMTP")
    ts.add_argument("email")
    sd = sub.add_parser("seed-demo")
    sd.add_argument("--if-empty", action="store_true")
    ev = sub.add_parser("eval-extraction")
    ev.add_argument("document", nargs="?")
    _llm_args(ev)
    ev.add_argument("--truth", default=None, help="vérité terrain YAML (par défaut : le pack)")
    ev.add_argument("--pack", default=None)
    ev.add_argument("--json", default=None, help="écrit aussi le rapport en JSON")
    ec = sub.add_parser("eval-corpus")
    ec.add_argument("corpus", nargs="?")
    _llm_args(ec)
    ec.add_argument("--reading-only", action="store_true", help="mesure seulement la lecture, sans IA")
    ec.add_argument("--json", default=None)
    ix = sub.add_parser("index-resources")
    ix.add_argument("--embed", default=None, help="ollama ou lexical (défaut : EMBED_PROVIDER)")
    ix.add_argument("--force", action="store_true", help="recalcule aussi les passages déjà indexés")
    pr = sub.add_parser("prepare-rephrasings")
    _llm_args(pr)
    pr.add_argument("--limit", type=int, default=None, help="nombre maximal de reformulations à produire")
    pr.add_argument("--pack", default=None, help="code du pack (défaut : NEORYS_DEFAULT_PACK)")
    pc = sub.add_parser("prepare-capsules")
    _llm_args(pc)
    pc.add_argument("--limit", type=int, default=None, help="nombre maximal de capsules à produire")
    pc.add_argument("--only", default=None, help="un seul besoin : code d'un prérequis (P3) ou d'une erreur type")
    pc.add_argument("--pack", default=None, help="code du pack (défaut : NEORYS_DEFAULT_PACK)")
    for name in ("capsules-status", "demo-capsule"):
        sub.add_parser(name).add_argument("--student", default="tom", help="identifiant de l'élève (défaut : tom)")
    er = sub.add_parser("eval-retrieval")
    er.add_argument("--embed", default=None, help="ollama ou lexical (défaut : EMBED_PROVIDER)")
    er.add_argument("--k", type=int, default=3)
    er.add_argument("--pack", default=None)
    sub.add_parser("ensure-app-role", help="crée ou met à jour le compte de base applicatif (RLS)")
    sub.add_parser("check-rls", help="indique si la RLS s'applique au compte applicatif")
    sub.add_parser("ent-demo-links")
    xb = sub.add_parser("xapi-backfill")
    xb.add_argument("--quiet", action="store_true")
    xe = sub.add_parser("xapi-export")
    xe.add_argument("--format", choices=("jsonl", "bkt"), default="jsonl")
    xe.add_argument("--out", default=None, help="fichier de sortie (défaut : sortie standard)")
    sub.add_parser("xapi-push")
    xf = sub.add_parser("xapi-forget")
    xf.add_argument("username", help="identifiant NEORYS de l'élève")
    args = ap.parse_args(argv)
    if getattr(args, "strategy", None):
        os.environ["EXTRACTION_STRATEGY"] = args.strategy
    if getattr(args, "no_cache", False):
        os.environ["LLM_CACHE"] = "false"
    get_settings.cache_clear()
    s = get_settings()

    if args.cmd in ("ensure-app-role", "check-rls"):
        from app.tenancy.dbrole import ensure_app_role, role_status

        cfg = get_settings()
        if args.cmd == "ensure-app-role":
            print(ensure_app_role(cfg.migration_database_url or cfg.database_url, cfg.database_url))
            return 0
        st = role_status(cfg.database_url)
        print(f"Compte {st.user} : superutilisateur={st.superuser}, contourne la RLS={st.bypass_rls}, "
              f"propriétaire des tables={st.owns_tables} -> RLS {'ACTIVE' if st.rls_active else 'INACTIVE'}")
        return 0 if st.rls_active else 1
    if args.cmd == "validate-country-pack":
        from app.country_packs.loader import available
        from app.country_packs.service import validate

        ok = True
        for target in [args.target] if args.target else available():
            pack, problems = validate(target)
            if pack is not None:
                print(f"Pack pays {pack.ref} ({pack.manifest.name}) : validation OK ({len(pack.structure.levels)} "
                      f"niveaux, {len(pack.subjects.catalog)} matières, "
                      f"{len(pack.curriculum.expectations)} attendus du programme).")
            else:
                ok = False
                print(f"Pack pays {target} : invalide\n" + "\n".join(f"- {p}" for p in problems))
        return 0 if ok else 1
    if args.cmd == "validate-pack":
        from app.packs.yaml_source import PackInvalid, read_pack_dir, validate_pack

        try:
            pack = read_pack_dir(Path(args.path or s.pack_dir))
        except PackInvalid as exc:
            print(exc)
            return 1
        report = validate_pack(pack)
        if report.ok:
            print(f"Pack {pack.manifest.id} v{pack.manifest.version} : validation OK "
                  f"({len(pack.competencies)} compétences, {len(pack.misconceptions)} erreurs types, "
                  f"{len(pack.activities)} activités, {len(pack.items)} questions).")
            return 0
        print("\n".join(f"- {e}" for e in report.errors))
        return 1

    if args.cmd == "eval-extraction":
        import json

        from app.llm.provider import LlmOutputInvalid, LlmUnavailable, get_provider
        from app.packs.yaml_source import read_and_validate
        from app.services.extraction_eval import evaluate_extraction, load_truth

        pack = read_and_validate(Path(args.pack or s.pack_dir))
        doc = Path(args.document or s.demo_dir / "documents" / "cours-equations.docx")
        try:
            report = evaluate_extraction(
                doc, pack, get_provider(args.provider, record=args.record, model=args.model),
                load_truth(Path(args.truth) if args.truth else None, pack),
                None if (args.provider or s.llm_provider) in ("offline", "replay") else _progress(doc.name))
        except (LlmUnavailable, LlmOutputInvalid) as exc:
            print(f"Extraction impossible : {exc}")
            return 1
        print(report.render())
        print(_usage_line([report.usage]))
        if args.json:
            Path(args.json).write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return 0

    if args.cmd == "eval-retrieval":
        from app.ai.embeddings import EmbeddingUnavailable, get_embedder
        from app.packs.yaml_source import read_and_validate
        from app.services.retrieval_eval import evaluate_retrieval

        try:
            report = evaluate_retrieval(read_and_validate(Path(args.pack or s.pack_dir)), get_embedder(args.embed),
                                        args.k)
        except EmbeddingUnavailable as exc:
            print(f"Plongements impossibles : {exc}")
            return 1
        print(report.render())
        return 0

    if args.cmd == "eval-corpus":
        import json

        from app.llm.provider import get_provider
        from app.services.corpus_eval import evaluate_corpus, render

        provider = None if args.reading_only else get_provider(args.provider, record=args.record, model=args.model)
        progress = None if provider is None or provider.name == "offline" else _corpus_progress()
        results = evaluate_corpus(Path(args.corpus or s.data_dir / "corpus"), provider, s.data_dir.parent, progress)
        print(render(results))
        if provider is not None:
            print(_usage_line([r.usage for r in results if r.usage]))
        if args.json:
            Path(args.json).write_text(json.dumps([r.to_dict() for r in results], ensure_ascii=False, indent=2,
                                                  default=str), encoding="utf-8")
        return 0 if all(r.reading_ok for r in results) else 1

    db = session_factory()()
    try:
        if args.cmd == "load-pack":
            from app.packs.loader import load_pack

            report = load_pack(db, Path(args.path or s.pack_dir))
            db.commit()
            print(report.summary())
        elif args.cmd == "index-resources":
            from app.ai.embeddings import get_embedder
            from app.services.indexing import index_all

            embedder = get_embedder(args.embed)
            print(f"Indexation avec {embedder.model_id}…")
            t0 = time.perf_counter()
            report = index_all(db, embedder, force=args.force,
                               on_progress=lambda res, rep: (db.commit(), print(f"  {res.title} : "
                                                                                f"{rep.embedded} passage(s)")))
            db.commit()
            print(report.summary() + f" ({time.perf_counter() - t0:.0f} s)")
            return 1 if report.error else 0
        elif args.cmd == "prepare-rephrasings":
            from sqlalchemy import select

            from app import models as m
            from app.ai.embeddings import get_embedder
            from app.llm.provider import LlmService, get_provider
            from app.packs.loader import pack_from_db
            from app.services.rephrasing import prepare_rephrasings

            code = args.pack or s.default_pack
            pack_row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == code))
            if pack_row is None:
                print(f"Pack inconnu en base : {code} (python -m app.cli load-pack)")
                return 1
            svc = LlmService(get_provider(args.provider, record=args.record, model=args.model), db)
            print(f"Préparation avec {svc.provider.name}. Sur CPU, compter plusieurs minutes par reformulation.")
            t0 = time.perf_counter()
            report = prepare_rephrasings(
                db, pack_from_db(db, code), pack_row, svc, get_embedder(), limit=args.limit,
                on_progress=lambda h, f, row, rep: print(
                    f"  {h.id} {f} : {'écartée (' + row.guard + ')' if row.guard else 'à valider'} "
                    f"[{time.perf_counter() - t0:.0f} s]"))
            print(report.summary())
            print(_usage_line([svc.usage]))
        elif args.cmd == "prepare-capsules":
            from sqlalchemy import select

            from app import models as m
            from app.ai.embeddings import get_embedder
            from app.llm.provider import LlmService, get_provider
            from app.packs.loader import pack_from_db
            from app.services.capsules import prepare_capsules

            code = args.pack or s.default_pack
            pack_row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == code))
            if pack_row is None:
                print(f"Pack inconnu en base : {code} (python -m app.cli load-pack)")
                return 1
            svc = LlmService(get_provider(args.provider, record=args.record, model=args.model), db)
            print(f"Préparation avec {svc.provider.name}. Sur CPU, compter de 5 à 15 minutes par capsule.")
            t0 = time.perf_counter()
            report = prepare_capsules(
                db, pack_from_db(db, code), pack_row, svc, get_embedder(), limit=args.limit, only=args.only,
                on_progress=lambda kind, target, row, rep: print(
                    f"  {target} : {'écartée (' + row.guard + ')' if row.guard else 'à valider'} "
                    f"[{time.perf_counter() - t0:.0f} s]"))
            print(report.summary())
            print(_usage_line([svc.usage]))
        elif args.cmd in ("capsules-status", "demo-capsule"):
            from app.services import demo_capsule

            try:
                lines = (demo_capsule.status if args.cmd == "capsules-status" else demo_capsule.prepare)(
                    db, args.student)
            except LookupError as exc:
                print(exc)
                return 1
            print("\n".join(lines))
        elif args.cmd == "check-exam-llm":
            from app.services import exams as xs

            ok, msg = xs.check_llm()
            print(msg)
            return 0 if ok else 1
        elif args.cmd == "demo-annales":
            from app.services import demo_exams

            try:
                print("\n".join(demo_exams.add(db)))
                db.commit()
            except LookupError as exc:
                print(exc)
                return 1
        elif args.cmd == "demo-moodle":
            from app.services import demo_moodle

            try:
                print("\n".join(demo_moodle.setup(db, args.tool_url)))
                db.commit()
            except LookupError as exc:
                print(exc)
                return 1
        elif args.cmd == "demo-moodle-quiz":
            from app.services import demo_moodle

            try:
                print("\n".join(demo_moodle.demo_quiz(db)))
                db.commit()
            except LookupError as exc:
                print(exc)
                return 1
        elif args.cmd == "demo-matieres":
            from app.services import demo_subjects

            try:
                print("\n".join(demo_subjects.add(db)))
                db.commit()
            except LookupError as exc:
                print(exc)
                return 1
        elif args.cmd == "demo-absences":
            from app.services import demo_attendance

            try:
                print("\n".join(demo_attendance.add(db)))
                db.commit()
            except LookupError as exc:
                print(exc)
                return 1
        elif args.cmd == "demo-parents":
            from app.services import demo_parents

            try:
                print("\n".join(demo_parents.add(db)))
                db.commit()
            except LookupError as exc:
                print(exc)
                return 1
        elif args.cmd == "notify-send":
            from app.services import notifications

            if not notifications.smtp_ready():
                print("SMTP non configuré (NEORYS_SMTP_HOST, NEORYS_SMTP_FROM) : les e-mails restent non envoyés.")
            r = notifications.send_pending(db)
            db.commit()
            print(f"{r['sent']} envoyés, {r['failed']} en échec, {r['skipped']} non envoyés")
        elif args.cmd == "notify-test":
            from email.message import EmailMessage

            from app.config import get_settings as _settings
            from app.services import notifications

            if not notifications.smtp_ready():
                print("SMTP non configuré : renseignez NEORYS_SMTP_HOST et NEORYS_SMTP_FROM dans backend/.env.")
                return 1
            msg = EmailMessage()
            msg["Subject"], msg["From"], msg["To"] = "NEORYS : essai d'envoi", _settings().smtp_from, args.email
            msg.set_content("Si vous lisez ce message, NEORYS peut envoyer les notifications par e-mail.")
            try:
                notifications._send(msg)
            except Exception as exc:  # noqa: BLE001
                print(f"Échec : {exc}")
                return 1
            print(f"E-mail d'essai envoyé à {args.email}.")
        elif args.cmd == "moodle-sync":
            from sqlalchemy import select

            from app import models as m
            from app.services import moodle

            for p in db.scalars(select(m.LtiPlatform).where(m.LtiPlatform.active.is_(True))):
                try:
                    r = moodle.sync(db, p)
                    db.commit()
                    print(f"{p.name} : {r['grades']} notes, {r['new']} nouvelles, {r['messages']} messages"
                          + (f", erreurs : {'; '.join(r['errors'])}" if r["errors"] else ""))
                except moodle.MoodleError as exc:
                    db.rollback()
                    print(f"{p.name} : {exc}")
        elif args.cmd == "demo-geometry":
            from app.services import demo_geometry

            try:
                print("\n".join(demo_geometry.add(db)))
                db.commit()
            except LookupError as exc:
                print(exc)
                return 1
        elif args.cmd == "demo-advice":
            from app.services import teacher_advice

            try:
                print("\n".join(teacher_advice.demo(db)))
            except LookupError as exc:
                print(exc)
                return 1
        elif args.cmd == "set-country-pack":
            from app.country_packs.loader import CountryPackError
            from app.country_packs.service import assign

            try:
                row = assign(db, args.country, args.code)
            except CountryPackError as exc:
                print(exc)
                return 1
            db.commit()
            print(f"Pays {row.code} : pack {row.pack_code + '@' + row.pack_version if row.pack_code else 'générique'}.")
        elif args.cmd == "reset-demo":
            from app.services.seed import reset_demo

            report = reset_demo(db)
            print(report.summary())
            print("Base de démonstration prête.")
        elif args.cmd == "ent-demo-links":
            from app.services.seed import apply_ent_links

            n = apply_ent_links(db)
            db.commit()
            print(f"Démo reliée à l'ENT simulé ({n} identifiant(s) ajouté(s)).")
        elif args.cmd == "xapi-backfill":
            from app.services import xapi

            counts = xapi.backfill(db)
            db.commit()
            if not args.quiet or any(counts.values()):
                print(f"Traces xAPI ajoutées : {counts['learning_event']} réponse(s), "
                      f"{counts['hint_request']} indice(s) ou solution(s), {counts['capsule_result']} capsule(s), "
                      f"{counts['exam_attempt']} copie(s) d'annale.")
        elif args.cmd == "xapi-export":
            from app.services import xapi

            fn = xapi.export_bkt if args.format == "bkt" else xapi.export_jsonl
            if args.out:
                with open(args.out, "w", encoding="utf-8", newline="") as f:
                    n = fn(db, f)
                print(f"{n} ligne(s) écrite(s) dans {args.out}", file=sys.stderr)
            else:
                fn(db, sys.stdout)
        elif args.cmd == "xapi-push":
            from app.services import xapi

            print(f"{xapi.push(db)} déclaration(s) envoyée(s) au LRS.")
        elif args.cmd == "xapi-forget":
            from sqlalchemy import select

            from app import models as m
            from app.services import xapi

            u = db.scalar(select(m.User).where(m.User.username == args.username))
            if u is None:
                print(f"Compte inconnu : {args.username}")
                return 1
            n = xapi.forget(db, u.id)
            db.commit()
            print(f"{n} déclaration(s) xAPI effacée(s) (pseudonyme {xapi.pseudonym(u.id)}).")
        elif args.cmd == "seed-demo":
            from app.services.seed import is_empty, reset_demo

            if args.if_empty and not is_empty(db):
                print("Base déjà initialisée : rien à faire.")
                return 0
            print(reset_demo(db).summary())
            print("Base de démonstration prête.")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
