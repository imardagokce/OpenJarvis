"""jarvis CLI with the arda extensions registered. Started by jarvis.ps1."""

import sys
from pathlib import Path

import fallback  # registers the "arda" engine
from openjarvis.cli import main


def ask_jarvis(question: str) -> None:
    """`ask "..."` goes to the same Jarvis as the talk/type session."""
    sys.path.insert(0, str(Path(__file__).resolve().parent / "voice"))
    from core import Jarvis, load_tools
    from listen import is_yes, load_settings

    def approve(action: str) -> bool:
        return is_yes(input(f"ONAY GEREKİYOR: {action}\n  'evet' yaz: "))

    cfg = load_settings()
    jarvis = Jarvis(
        fallback.FallbackEngine(), load_tools(cfg["tools"]), approve, city=cfg["city"]
    )
    print(jarvis.ask(question))


if __name__ == "__main__":
    args = sys.argv[1:]
    # with options (-m, --agent, ...) it is upstream's own ask
    if args[:1] == ["ask"] and args[1:] and not any(a.startswith("-") for a in args[1:]):
        ask_jarvis(" ".join(args[1:]))
    else:
        main()
