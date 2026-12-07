"""Launch the three-stage chip leakage workshop."""
from helper import KEY_FORMATS, HelperBot, HelperPanel, describe_game
from session import Game
from terminal import Terminal


def main():
    helper = HelperBot(lambda: describe_game(game))

    def submit(value):
        # The optional helper key is requested once, before the username.
        if terminal.mask_input:
            terminal.mask_input = False
            terminal.prompt = "username> "
            if value.strip():
                print(helper.configure(value))
            if not helper.configured:
                print("Helper bot not connected. Click the HELP button in the top-right corner "
                      "to add a key later.")
            print("Please type your WPI username:")
            return
        return game.submit(value)

    # The callback is evaluated only after the window and game are initialized.
    terminal = Terminal(submit)
    game = Game(terminal)
    terminal.helper = HelperPanel(helper)
    terminal.write("CHIP LAB / Side-channel workshop")
    terminal.write("Type help for available commands.")
    terminal.write(f"Optional AI helper: paste an API key ({KEY_FORMATS}) with Ctrl+V and press "
                   "Enter, or press Enter to skip.")
    terminal.prompt = "api-key> "
    terminal.mask_input = True
    terminal.run()


if __name__ == "__main__":
    main()
