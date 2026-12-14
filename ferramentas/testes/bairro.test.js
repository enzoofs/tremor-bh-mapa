// Roda com: node --test ferramentas/testes/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const html = fs.readFileSync(path.join(__dirname, "..", "mapa_publico.html"), "utf8");
const trecho = html.match(/\/\/ <bairro>([\s\S]*?)\/\/ <\/bairro>/)?.[1] ?? "";
const { dentro, resumirBairro } = new Function(`${trecho}; return { dentro, resumirBairro };`)();

const ANEL = [0, 0, 10, 0, 10, 10, 0, 10, 0, 0], FURO = [4, 4, 6, 4, 6, 6, 4, 6, 4, 4];
const rua = (nome, rms, lon) => [nome, rms, 0, 1, [lon, 1, lon, 2], 0];
const lenta = (nome, kmh, lon) => [nome, 1, [lon, 1, lon, 2], [[kmh, 0], 0]];

test("dentro respeita borda de fora e buraco no meio", () => {
  assert.equal(dentro(1, 1, [ANEL, FURO]), true);
  assert.equal(dentro(5, 5, [ANEL, FURO]), false);
  assert.equal(dentro(11, 5, [ANEL]), false);
});

test("resume só o que está dentro do bairro", () => {
  const dados = { ruim: 0.85, ruas: [...Array.from({ length: 50 }, (_, i) => rua(i % 5, i < 10 ? 0.9 : 0.5, 3)), rua(9, 9, 20)] };
  const lentidao = { ruas: [...Array.from({ length: 40 }, (_, i) => lenta(i % 5, 30, 3)), lenta(9, 1, 20)] };
  assert.deepEqual(resumirBairro([ANEL], dados, lentidao), { km: 2.5, rms: 0.5, ruins: 20, kmh: 30 });
});

test("pouca medição ou uma avenida só não vira nota do bairro", () => {
  const poucas = { ruim: 0.85, ruas: Array.from({ length: 39 }, (_, i) => rua(i % 5, 0.9, 3)) };
  const avenida = { ruim: 0.85, ruas: Array.from({ length: 80 }, () => rua(0, 0.9, 3)) };
  const nada = { ruas: [] };
  assert.deepEqual(resumirBairro([ANEL], poucas, nada), { km: 1.95, rms: null, ruins: null, kmh: null });
  assert.equal(resumirBairro([ANEL], avenida, nada).rms, null);
});
