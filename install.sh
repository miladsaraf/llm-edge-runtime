#!/bin/sh
# LLM Edge Runtime installer (macOS/Linux): installs from GitHub and prints next steps.
set -eu

if ! command -v python3 >/dev/null 2>&1; then
  echo "error: python3 is required (3.9+). Install it from https://www.python.org/downloads/ and re-run." >&2
  exit 1
fi

echo "Installing LLM Edge Runtime from GitHub..."
python3 -m pip install --user --upgrade "git+https://github.com/datanito/llm-edge-runtime.git"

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
