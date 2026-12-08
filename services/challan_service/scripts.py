from scripts.seed_db import seed_db


if __name__ == "__main__":
    import sys

    seed_db(seed_method=sys.argv[1] if len(sys.argv) > 1 else "cold")
