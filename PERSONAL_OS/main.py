import sys
from core.command_router import CommandRouter

_router = CommandRouter()


def run_command(command_id):
    return _router.run_command_id(command_id)


def run_natural_phrase(phrase):
    return _router.run_phrase(phrase)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso:")
        print("  python main.py <command_id>")
        print("  python main.py speak \"<frase>\"")
        sys.exit(1)

    if sys.argv[1] == "speak":
        if len(sys.argv) < 3:
            print("Ejemplo: python main.py speak \"Abre mi proyecto PERSONAL_OS\"")
            sys.exit(1)
        run_natural_phrase(" ".join(sys.argv[2:]))
    else:
        run_command(sys.argv[1])