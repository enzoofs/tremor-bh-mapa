// Roda com: node --test ferramentas/testes/*.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { analisar, acharBairro, linkBairro, lerAnalises } = require("../analises.js");
// as contas de bairro são as mesmas da página: o teste usa o trecho que vai para o ar
const html = fs.readFileSync(path.join(__dirname, "..", "mapa_publico.html"), "utf8");
const trecho = html.match(/\/\/ <bairro>([\s\S]*?)\/\/ <\/bairro>/)[1];
const ajuda = new Function(`${trecho}; return { dentro, mediana };`)();

// bairro Alfa: quadrado de 0 a 1 grau; bairro Beta: de 2 a 3
const quadrado = (x) => [[x, 0, x + 1, 0, x + 1, 1, x, 1, x, 0]];
const bairros = [["Alfa", 100, null, quadrado(0)], ["Beta", 200, null, quadrado(2)], ["Vazio", 0, null, quadrado(5)]];
const nomes = ["", "Avenida Ruim", "Rua Um", "Rua Dois", "Rua Três", "Rua Quatro", "Rua Pedra", "Rua Um Dois"];
// n pedaços seguidos da rua a partir de (x, y); calc = calçamento
const pedacos = (nome, rms, x, y, n, conf = 0, calc = 0) =>
  Array.from({ length: n }, (_, i) => [nome, rms, conf, 0, [x + i * 0.0005, y, x + i * 0.0005 + 0.0004, y], calc]);
const dados = {
  nomes, ruim: 0.85, buracos: [[2, 3, 0, 0.5, 0.5], [2, 3, 0, 0.6, 0.5], [2, 3, 0, 2.5, 0.5], [2, 3, 0, 9, 9]],
  ruas: [
    ...pedacos(1, 1.0, 0.1, 0.1, 20), ...pedacos(1, 0.3, 0.111, 0.1, 10),        // avenida em Alfa: 20 de 30 ruins
    ...pedacos(2, 0.3, 0.1, 0.2, 10), ...pedacos(3, 0.3, 0.1, 0.3, 10), ...pedacos(4, 0.3, 0.1, 0.4, 10), ...pedacos(5, 0.3, 0.1, 0.5, 10),
    ...pedacos(6, 1.5, 0.1, 0.6, 10, 0, 1),                                        // rua de calçamento
    ...pedacos(2, 1.0, 2.1, 0.2, 10),                                              // outra "Rua Um", longe, em Beta
    ...pedacos(7, 1.0, 9, 9, 30),                                                  // fora de BH
  ],
};
const r = analisar(dados, bairros, ajuda);

test("só conta o que está dentro de BH", () => {
  assert.equal(r.pedacos, 90);
  assert.equal(r.ruinsPct, 44);   // 20 da avenida + 10 de calçamento + 10 da outra Rua Um = 40 de 90
});

test("ruas de mesmo nome e longe uma da outra são ruas diferentes", () => {
  const um = r.ruas.filter((x) => x.nome === "Rua Um");
  assert.deepEqual(um.map((x) => [x.bairro, x.pct]), [["Beta", 100], ["Alfa", 0]]);
});

test("avenidas e ruas separadas; calçamento à parte", () => {
  assert.deepEqual(r.avenidas.map((x) => [x.nome, x.pct, x.km]), [["Avenida Ruim", 67, 1.5]]);
  assert.ok(!r.ruas.some((x) => x.nome === "Rua Pedra"));
  assert.deepEqual(r.calcamento.map((x) => x.nome), ["Rua Pedra"]);
  assert.equal(r.piso.calcamento, 100);
  assert.equal(r.piso.asfalto, 38);   // 30 de 80
});

test("bairro só entra no ranking com medição suficiente", () => {
  assert.deepEqual(r.bairros.map((b) => [b.nome, b.posicao]), [["Alfa", 1]]);
  assert.equal(r.bairros[0].pct, 38);       // 30 de 80 em Alfa
  assert.equal(r.bairros[0].solavancos, 2);
  assert.equal(r.bairros[0].porKm, 0.5);
  const beta = r.todos.find((b) => b.nome === "Beta");
  assert.deepEqual([beta.km, beta.posicao], [0.5, null]);
});

test("busca de bairro ignora acento e maiúscula", () => {
  assert.equal(acharBairro(r, "  ALFA ").nome, "Alfa");
  assert.equal(acharBairro(r, "vaz").nome, "Vazio");
  assert.equal(acharBairro(r, "zzz"), null);
});

test("link da análise vai e volta", () => {
  assert.equal(linkBairro("São José"), "#analises/S%C3%A3o%20Jos%C3%A9");
  assert.deepEqual(lerAnalises("#analises/S%C3%A3o%20Jos%C3%A9"), { bairro: "São José" });
  assert.deepEqual(lerAnalises("#analises"), { bairro: null });
  assert.equal(lerAnalises("#tremor/-19.9/-43.9"), null);
  assert.equal(lerAnalises("#analises/%E0%A4%A"), null);
});

test("conta a parte medida 4 vezes ou mais", () => {
  const varias = { ...dados, ruas: [...pedacos(2, 0.3, 0.1, 0.2, 6), ...pedacos(3, 0.3, 0.1, 0.3, 3, 1), ...pedacos(4, 0.3, 0.1, 0.4, 1, 2)] };
  const v = analisar(varias, bairros, ajuda);
  assert.deepEqual([v.umaPct, v.confiavelPct], [60, 10]);
});
