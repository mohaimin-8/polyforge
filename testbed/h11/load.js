// H11's load (programme 2): the requests of testbed/hvpa/load/rate.js, with two things more in the summary that let a
// run be read beside the twin: when the load began, and how many requests of each minute were on time.
//
// Open loop: one rate per step of the schedule, held for step_s. A new connection per request, so that kube-proxy
// spreads the requests over all pods, new ones included. A request is on time when it is answered with 200 within the
// SLO. One that k6 could not start (dropped_iterations) is late. The load ends when its last request was answered or
// has run into TIMEOUT_S, so none is cut off uncounted.
//
//   k6 run -e SCHEDULE=/m/schedule.json /m/rate.js
import http from 'k6/http';
import exec from 'k6/execution';
import { Gauge, Rate, Trend } from 'k6/metrics';

const S = JSON.parse(open(__ENV.SCHEDULE));
const TARGET = __ENV.TARGET || 'http://cpuburn.pf-hvpa/work';
const TIMEOUT_S = 60;
const MINUTES = Math.ceil((S.rates.length * S.step_s) / 60);

const latency = new Trend('latency', true);
const onTime = new Rate('on_time');
const began = new Gauge('began_ms');

const perMinute = (r) => Math.round(r * 60);

const stages = [];
for (const r of S.rates) {
  stages.push({ target: perMinute(r), duration: '0s' });
  stages.push({ target: perMinute(r), duration: `${S.step_s}s` });
}

const thresholds = {}; // none can fail: k6 keeps the numbers of a tag only when a threshold names it
for (let m = 0; m < MINUTES; m += 1) thresholds[`on_time{minute:${m}}`] = ['rate>=0'];

export const options = {
  noConnectionReuse: true,
  discardResponseBodies: true,
  thresholds,
  scenarios: {
    h11: {
      executor: 'ramping-arrival-rate',
      startRate: perMinute(S.rates[0]),
      timeUnit: '1m',
      preAllocatedVUs: 50,
      maxVUs: S.max_vus,
      gracefulStop: `${TIMEOUT_S + 5}s`,
      stages,
    },
  },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max', 'count'],
};

export default function () {
  const start = exec.scenario.startTime;
  if (exec.scenario.iterationInTest === 0) began.add(start);
  const minute = `${Math.min(MINUTES - 1, Math.floor((Date.now() - start) / 60000))}`;
  const res = http.get(TARGET, { timeout: `${TIMEOUT_S}s` });
  latency.add(res.timings.duration);
  onTime.add(res.status === 200 && res.timings.duration <= S.slo_s * 1000, { minute });
}

export function handleSummary(data) {
  return { stdout: `-----BEGIN H11 LOAD-----\n${JSON.stringify(data.metrics)}\n-----END H11 LOAD-----\n` };
}
