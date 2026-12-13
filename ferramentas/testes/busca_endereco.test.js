// Rodar: node --test ferramentas/testes/
const test = require("node:test");
const assert = require("node:assert");
const { criarBusca } = require("../busca_endereco.js");

// p = número, latitude e longitude em sequência, cada um como diferença do anterior (1e-5 grau)
const rua = (n, b, c, nums) => {
  let a = [0, 0, 0];
  return { n, b, c, p: nums.flatMap((x) => { const d = x.map((v, i) => v - a[i]); a = x; return d; }) };
};
const BASE = [
  rua("Avenida Silva Lobo", "Grajau", "Belo Horizonte", [[1480, -1993750, -4396916], [1600, -1993850, -4396800]]),
  rua("Rua Silva Lobo", "Centro", "Contagem", [[10, -1990000, -4403000]]),
  rua("Rua Lassance", "Boa Vista", "Belo Horizonte", [[110, -1989237, -4389532]]),
  rua("Avenida Teresa Cristina", "Calafate", "Belo Horizonte", [[500, -1992000, -4397000]]),
  rua("Rua Doutor José Silva", "Centro", "Belo Horizonte", [[5, -1991000, -4393000]]),
  rua("Rua Vinte e Um de Abril", "Centro", "Belo Horizonte", [[21, -1991000, -4393000]]),
  rua("Rua 21 de Abril", "Centro", "Sabara", [[30, -1989000, -4382000]]),
];
const buscar = criarBusca(BASE);
const primeiro = (q) => buscar(q)[0];

test("acha rua e número exatos", () => {
  const r = primeiro("avenida silva lobo 1480");
  assert.deepEqual([r.rua, r.numero, r.exato, r.lat, r.lon], ["Avenida Silva Lobo", 1480, true, -19.9375, -43.96916]);
});
test("número que não existe leva ao mais próximo e avisa", () => {
  const r = primeiro("silva lobo, 1500");
  assert.deepEqual([r.numero, r.exato, r.pedido], [1480, false, 1500]);
});
test("aceita endereço colado do Google ou da Uber", () => {
  const r = primeiro("Av. Silva Lobo, 1600 - Grajaú, Belo Horizonte - MG, 30431-262, Brasil");
  assert.deepEqual([r.rua, r.numero], ["Avenida Silva Lobo", 1600]);
});
test("ignora acento, maiúscula, abreviação e grafia", () => {
  assert.equal(primeiro("TEREZA CRISTINA").rua, "Avenida Teresa Cristina");
  assert.equal(primeiro("r. dr. jose silva 5").rua, "Rua Doutor José Silva");
});
test("cidade ou bairro desempata", () => assert.equal(primeiro("silva lobo contagem").cidade, "Contagem"));
test("acha enquanto digita", () => assert.equal(primeiro("lassan").rua, "Rua Lassance"));
test("número que faz parte do nome não vira número da casa", () => {
  const r = primeiro("rua 21 de abril 30");
  assert.deepEqual([r.rua, r.numero, r.exato], ["Rua 21 de Abril", 30, true]);
});
test("sem número vai para o meio da rua", () => assert.equal(primeiro("rua lassance").numero, null));
test("texto curto ou desconhecido não devolve nada", () => {
  assert.deepEqual(buscar(""), []);
  assert.deepEqual(buscar("xyzabc"), []);
  assert.deepEqual(buscar("rua"), []);
  assert.deepEqual(buscar("belo horizonte"), []);
});
test("número exato vem antes de aproximado em ruas de mesmo nome", () => {
  const muitos = Array.from({ length: 900 }, (_, i) => [51 + i, -1990000, -4403000]);
  const b = criarBusca([rua("Rua Um", "A", "Contagem", muitos), rua("Rua Um", "B", "Contagem", [[50, -1985000, -4403000]])]);
  assert.equal(b("rua um 50")[0].bairro, "B");
});
