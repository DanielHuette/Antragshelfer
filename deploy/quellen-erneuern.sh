#!/usr/bin/env bash
set -euo pipefail

main() {
  work=/opt/privat/antragshelfer/quellen
  [[ -d "$work/.git" ]] || git clone --quiet git@github-privat:DanielHuette/Antragshelfer.git "$work"
  cd "$work"
  git fetch --quiet origin main
  git checkout --quiet --force -B main origin/main
  uv sync --locked --quiet
  uv run antragshelfer sources
  git diff --quiet -- data/quellen.jsonl data/faq.jsonl && exit 0
  git add data/quellen.jsonl data/faq.jsonl
  git -c user.name="DanielHütte" -c user.email="dhuette@gmx.net" commit --quiet -m "Refresh official sources"
  git push --quiet origin main
}

main "$@"
