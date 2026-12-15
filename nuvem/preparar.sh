#!/usr/bin/env bash
# Deixa o computador do GitHub igual à pasta do PC: segredos, malha de ruas e as partes do site que não mudam.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${NA_REGUA:?falta o segredo}" "${TREMOR_BH:?falta o segredo}" "${PRIVACIDADE:?falta o segredo}"
mkdir -p ~/.segredos geo site-publico
printf %s "$NA_REGUA" > ~/.segredos/na-regua-supabase.txt
printf %s "$TREMOR_BH" > ~/.segredos/tremor-bh-supabase.txt
printf %s "$PRIVACIDADE" > privacidade.json
gunzip -c nuvem/vias_todas.json.gz > geo/vias_todas.json
gunzip -c nuvem/bairros.json.gz > site-publico/bairros.json
baixar() { curl -fsS --compressed --retry 5 --retry-all-errors -o "site-publico/$2" "https://tremor-bh.vercel.app/$1"; }
baixar "" index.html
baixar baixar baixar.html
cp ferramentas/marca/* site-publico/  # logo, ícones, fonte e prévia do link vêm do próprio repositório
for f in busca_endereco.js enderecos.json tremor-bh.apk versao.json dados.json; do baixar "$f" "$f"; done
python3 -I -c 'import sys; sys.path.insert(0, "ferramentas"); import mapa_publico; print(mapa_publico.config_vercel(), end="")' > site-publico/vercel.json
