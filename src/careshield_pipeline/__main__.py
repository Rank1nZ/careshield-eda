"""Command line:  python -m careshield_pipeline run [--force] [--trigger SCHEDULE]
                  python -m careshield_pipeline watch
                  python -m careshield_pipeline selftest   (models only, no database)"""
import argparse
import json


def main():
    ap = argparse.ArgumentParser(prog="careshield_pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the pipeline once")
    r.add_argument("--force", action="store_true", help="re-train all models even if nothing changed")
    r.add_argument("--trigger", default="MANUAL", choices=["MANUAL", "SCHEDULE", "FILE_EVENT", "APP"])
    sub.add_parser("watch", help="run the pipeline whenever lake files change")
    sub.add_parser("selftest", help="train and evaluate the models from the lake files only")
    a = ap.parse_args()
    if a.cmd == "run":
        from .run import run_pipeline
        print(json.dumps(run_pipeline(a.trigger, a.force), indent=2, default=str))
    elif a.cmd == "watch":
        from .watch import watch
        watch()
    else:
        from .selftest import selftest
        print(json.dumps(selftest(), indent=2))


if __name__ == "__main__":
    main()
