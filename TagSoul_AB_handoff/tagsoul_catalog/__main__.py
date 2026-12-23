import argparse
import json
from pathlib import Path
from .catalog import import_catalog


def main():
    parser = argparse.ArgumentParser(description="TagSoul catalog module")
    parser.add_argument("command", choices=("import", "serve"))
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--db", type=Path, default=Path("catalog.sqlite"))
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.command == "import":
        print(json.dumps(import_catalog(args.data, args.db), ensure_ascii=False))
    else:
        import uvicorn
        from .api import create_app
        uvicorn.run(create_app(args.db, args.data / "images"), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()

