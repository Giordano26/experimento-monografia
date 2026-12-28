// Sistema A (SPEC 6). O k6 so espera o instante, envia e anota: nada de sorteio, metrica ou repeticao aqui.
// A lista e a conversao da saida ficam em experimento/chegadas.py. Sai uma linha por envio:
// seq,tipo,planejado_ms,enviado_ms,recebido_ms,http,error_code,codigo,cobrado
import http from 'k6/http';
import exec from 'k6/execution';
import { sleep } from 'k6';
import { SharedArray } from 'k6/data';

const LISTA = new SharedArray('chegadas', () => JSON.parse(open(__ENV.CHEGADAS))); // [ms desde o instante 0, tipo]
const T0 = Number(__ENV.T0_MS);              // instante 0, relógio de parede, em ms
const DESISTE = Number(__ENV.DESISTENCIA_MS);

export const options = {
  systemTags: [],
  scenarios: { carga: {
    executor: 'shared-iterations',
    vus: Math.min(Number(__ENV.VUS), LISTA.length),
    iterations: LISTA.length,
    maxDuration: '20m', gracefulStop: '10s',
  } },
};

export default function () {
  const seq = exec.scenario.iterationInTest;
  const [ms, tipo] = LISTA[seq];
  const planejado = T0 + ms;
  const falta = planejado - Date.now();
  if (falta > 0) sleep(falta / 1000);

  const enviado = Date.now();
  const opcoes = { timeout: Math.max(1, planejado + DESISTE - enviado) };
  let r;
  if (tipo === 0) {
    const id = `${__ENV.PREFIXO}-${String(seq).padStart(6, '0')}`;
    opcoes.headers = { 'Content-Type': 'application/json', 'X-Id-Pagamento': id };
    r = http.post(__ENV.URL_PAGAMENTO, JSON.stringify({ idPagamento: id, valorCentavos: 1000 }), opcoes);
  } else {
    r = http.get(__ENV.URL_CONSULTA, opcoes);
  }
  const recebido = Date.now();

  let codigo = '', cobrado = '';
  if (tipo === 0 && r.status !== 200 && r.body) {
    try { const c = r.json(); codigo = c.codigo || ''; if (c.cobrado === false) cobrado = 'false'; } catch (e) { codigo = 'ILEGIVEL'; }
  }
  console.log(`${seq},${tipo},${planejado.toFixed(3)},${enviado},${recebido},${r.status},${r.error_code},${codigo},${cobrado}`);
}
