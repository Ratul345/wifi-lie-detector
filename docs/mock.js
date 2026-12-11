// Browser-only demo: stands in for lie_detector.py with a made-up signal.
(() => {
  const blank = () => ({ phase: 'idle', left: 0, round: 0, total: 0, prompt: null, limit: null,
                         rounds: [], result: null, error: null });
  let state = blank(), run = 0, moving = false;
  const history = [];
  const sleep = ms => new Promise(done => setTimeout(done, ms));

  setInterval(() => {
    if (['idle', 'done'].includes(state.phase)) return;
    const spread = moving ? 5 : 0.7;
    history.push(Math.round(-55 + (Math.random() - 0.5) * 2 * spread));
    if (history.length > 120) history.shift();
  }, 200);

  async function wait(seconds, phase, mine) {
    for (let left = seconds; left > 0; left--) {
      if (mine !== run) return false;
      Object.assign(state, { phase, left });
      await sleep(1000);
    }
    return mine === run;
  }

  function summarize(rounds) {
    const total = rounds.length;
    const correct = rounds.filter(r => r.truth === r.guess).length;
    let ways = 0, term = 1;
    for (let k = 0; k <= total; k++) {
      if (k >= correct) ways += term;
      term = term * (total - k) / (k + 1);
    }
    const chance = ways / 2 ** total;
    return {
      total, correct,
      missed: rounds.filter(r => r.truth && !r.guess).length,
      false_alarms: rounds.filter(r => r.guess && !r.truth).length,
      coin_chance: chance,
      verdict: chance <= 0.05 ? 'REAL SIGNAL' : correct * 2 > total ? 'NOT PROVEN' : 'NO BETTER THAN A COIN'
    };
  }

  async function start(total) {
    const mine = ++run;
    history.length = 0;
    moving = false;
    state = { ...blank(), phase: 'starting', total };
    if (!await wait(3, 'settle', mine) || !await wait(4, 'calibrating', mine)) return;
    state.limit = 0.8;
    const plan = Array.from({ length: total }, (_, i) => i % 2 === 0);
    for (let i = total - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [plan[i], plan[j]] = [plan[j], plan[i]];
    }
    for (let i = 0; i < total; i++) {
      const walking = plan[i];
      Object.assign(state, { round: i + 1, prompt: walking ? 'WALK' : 'STILL' });
      moving = walking;
      if (!await wait(2, 'ready', mine) || !await wait(4, 'measuring', mine)) return;
      // The pretend detector is wrong now and then, like a real one.
      const guess = Math.random() < 0.15 ? !walking : walking;
      state.rounds = [...state.rounds, { truth: walking, guess }];
    }
    Object.assign(state, { phase: 'done', prompt: null, result: summarize(state.rounds) });
  }

  window.fetch = async (path, options = {}) => {
    if (path === '/start') start(JSON.parse(options.body).rounds);
    if (path === '/stop') { run++; state = blank(); }
    return new Response(JSON.stringify({ ...state, history, source: 'SIMULATED', simulated: true }));
  };
})();
