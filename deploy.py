from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parent
COMPOSE_FILE = ROOT / "compose.prod.yml"
COMPOSE = ["docker", "compose", "-f", str(COMPOSE_FILE)]


def main():
    subprocess.run([*COMPOSE, "pull"], cwd=ROOT, check=True)
    subprocess.run([*COMPOSE, "up", "-d", "--force-recreate"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
