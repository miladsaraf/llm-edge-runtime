#!/bin/sh
# LLM Edge Runtime installer (macOS/Linux): installs from GitHub and prints next steps.
set -eu

if ! command -v python3 >/dev/null 2>&1; then
  echo "error: python3 is required (3.9+). Install it from https://www.python.org/downloads/ and re-run." >&2
  exit 1
fi

echo "Installing LLM Edge Runtime from GitHub..."
python3 -m pip install --user --upgrade "git+https://github.com/miladsaraf/llm-edge-runtime.git"

# Make the `llm-edge` command resolvable: pip --user may place scripts in a
# user-base bin dir that is not on PATH. Link into ~/.local/bin and ensure it
# is on PATH for future shells.
BIN_SRC="$(python3 -c 'import sysconfig; print(sysconfig.get_path("scripts"))')/llm-edge"
if [ -x "$BIN_SRC" ]; then
  mkdir -p "$HOME/.local/bin"
  ln -sf "$BIN_SRC" "$HOME/.local/bin/llm-edge"
fi
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) printf '\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "$HOME/.zshrc"
     echo "Added ~/.local/bin to PATH in ~/.zshrc — open a new terminal to use llm-edge." ;;
esac
command -v llm-edge >/dev/null 2>&1 && echo "llm-edge command ready: $(command -v llm-edge)" || echo "note: open a new terminal, then run: llm-edge doctor"

echo ""
echo "Installed. Next steps:"
echo "  1. Download the model from https://huggingface.co/datanito/Datanito-OSS-1-1.5B"
echo "  2. Start the backend (llama.cpp example):"
echo "     llama-server -m datanito-oss-1-1.5b-iq4_xs.gguf --mmproj datanito-oss-1-1.5b.mmproj \\"
echo "       --jinja --reasoning-format deepseek -c 8192 -ngl 999 -fa on -ctk q8_0 -ctv q8_0 --port 8080"
echo "  3. Run the workstation:"
echo "     llm-edge up --backend llamacpp --endpoint http://127.0.0.1:8080 --model datanito-oss-1:1.5b-iq4_xs"
echo "  4. Open http://127.0.0.1:8787"
echo ""
echo "Check your machine any time with: llm-edge doctor"
