// Loads the reviewer screen's own model code outside a browser and prints the review
// queue it builds for a batch state read from stdin. Used by tests/test_final_qa.py.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const source = fs.readFileSync(path.join(__dirname, '..', 'intake_engine', 'web', 'src', 'app', 'component.js'), 'utf8');
const noop = () => {};
const sandbox = {
  console,
  DCLogic: class { constructor(props) { this.props = props; } setState(u) { Object.assign(this.state, typeof u === 'function' ? u(this.state) : u); } },
  localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
  window: { addEventListener: noop, removeEventListener: noop, location: { hash: '' } },
  document: { addEventListener: noop, removeEventListener: noop, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null },
  location: { hash: '' },
};
vm.runInNewContext(source + '\n;this.Component = Component;', sandbox);

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const screen = new sandbox.Component({});
Object.assign(screen.state, { data: input.state, batchId: input.state.batch_id || 'b', screen: 'work', deferred: input.deferred || {} });
const M = screen.model();
const Q = screen.queue(M, screen.state);
const brief = (it) => ({ id: it.id, kind: it.kind, state: it.state, why: it.why || '' });
process.stdout.write(JSON.stringify({
  live: Q.live.map(brief), deferred: Q.deferred.map(brief), approve: Q.approve.map(brief),
  waiting: Q.waiting.map(brief), done: Q.done.map(brief), next: Q.next ? Q.next.id : null,
  first: Q.seq[0] ? Q.seq[0].id : null, links: M.links.length, records: M.recs.length,
}));
