import {checkWillowCoverage, WILLOW_PERIOD} from './period-check.mjs';

const view = document.querySelector('#view');
const persona = document.querySelector('#persona');
const dialog = document.querySelector('#dialog');
const locationLabel = document.querySelector('#location');
const guideReturn = document.querySelector('#guide-return');
const checksNav = document.querySelector('[data-view="checks"]');
const toast = document.querySelector('#toast');

const state = {
  workspace: null,
  screen: 'guide',
  workTab: 'reviews',
  selectedId: null,
  guideSource: null,
  designChoices: {question: 'question-problem', branch: 'branch-review'},
  busy: false,
  toastTimer: null,
};

const screenNames = {guide: 'Start here', work: 'My work', checks: 'Checks', followups: 'Follow-ups'};
const guideTargets = {
  'priya-willow': {userId: 'priya', requestId: 'willow-renewal'},
  'sam-willow': {userId: 'sam', requestId: 'willow-renewal', waiting: 'Willow Labs will appear here once Priya flags it.'},
  'alex-willow': {userId: 'alex', requestId: 'willow-renewal', workTab: 'submissions'},
  'alex-roster': {userId: 'alex', requestId: 'platform-roster'},
  'dana-checks': {userId: 'dana', screen: 'checks'},
};
const statusLabels = {
  awaiting_submission: ['Awaiting evidence', 'neutral'],
  primary_review: ['Primary review', 'blue'],
  exception_review: ['Second review', 'amber'],
  changes_requested: ['Changes requested', 'amber'],
  approved: ['Approved', 'green'],
};
const routingLabels = {
  flagged: 'If evidence is flagged',
  high_impact: 'If high impact or flagged',
  always: 'For every submission',
  none: 'Single review',
};

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value == null) continue;
    if (name.startsWith('on')) node.addEventListener(name.slice(2), value);
    else if (value === true) node.setAttribute(name, '');
    else if (value !== false) node.setAttribute(name, String(value));
  }
  node.append(...children.flat().filter(child => child != null));
  return node;
}

function button(label, onClick, variant = '') {
  return el('button', {type: 'button', class: `button ${variant}`, onclick: onClick}, label);
}

async function api(path, method = 'GET', payload) {
  const options = {method};
  if (payload !== undefined) {
    options.headers = {'Content-Type': 'application/json'};
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
  return data;
}

function notify(message, isError = false) {
  clearTimeout(state.toastTimer);
  toast.classList.toggle('is-error', isError);
  toast.textContent = message;
  toast.classList.add('is-visible');
  state.toastTimer = setTimeout(() => {
    toast.classList.remove('is-visible');
    toast.textContent = '';
  }, 5200);
}

function userName(id) {
  return state.workspace.users.find(user => user.id === id)?.name || '—';
}

function firstName(id) {
  return userName(id).split(' ')[0];
}

function formatDate(value) {
  if (!value) return '—';
  const date = new Date(value.length === 10 ? `${value}T12:00:00` : value);
  return new Intl.DateTimeFormat(undefined, {month: 'short', day: 'numeric'}).format(date);
}

function dateAfter(days) {
  const date = new Date();
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

function dueDate(request) {
  return request.state === 'changes_requested' ? request.correctionDueDate : request.dueDate;
}

function mayAct(request, action) {
  return request.allowedActions.includes(action);
}

function isReview(request) {
  return mayAct(request, 'approve');
}

function byAttention(a, b, actionable) {
  return Number(actionable(b)) - Number(actionable(a))
    || Number(b.overdue) - Number(a.overdue)
    || Number(b.atRisk) - Number(a.atRisk)
    || (dueDate(a) || '').localeCompare(dueDate(b) || '');
}

function badge(label, tone) {
  return el('span', {class: `badge badge-${tone}`}, label);
}

function statusBadges(request) {
  const [label, tone] = statusLabels[request.state] || [request.state, 'neutral'];
  return [
    badge(label, tone),
    request.atRisk && badge('Risk open', 'red'),
    request.overdue && badge('Overdue', 'red'),
  ].filter(Boolean);
}

function heading(title, description, right) {
  return el('header', {class: 'view-heading'},
    el('div', {}, el('h1', {}, title), el('p', {}, description)), right);
}

function empty(title, description) {
  return el('div', {class: 'empty'}, el('h2', {}, title), el('p', {}, description));
}

function renderPersona() {
  const {actor, users} = state.workspace;
  persona.replaceChildren(...users.map(user => el('option', {value: user.id}, `${user.name} · ${user.title}`)));
  persona.value = actor.id;
  const initials = actor.name.split(' ').map(part => part.at(0)).slice(0, 2).join('');
  document.querySelector('#persona-avatar').textContent = initials;
  document.querySelector('#persona-name').textContent = actor.name;
  document.querySelector('#persona-role').textContent = actor.title;
  persona.disabled = state.busy;
}

function render() {
  if (!state.workspace) return;
  checksNav.hidden = !state.workspace.actor.canManageChecks;
  if (state.screen === 'checks' && checksNav.hidden) {
    state.screen = 'work';
    state.selectedId = null;
  }
  locationLabel.textContent = screenNames[state.screen];
  guideReturn.hidden = !state.guideSource;
  for (const navigationButton of document.querySelectorAll('[data-view]')) {
    const selected = navigationButton.dataset.view === state.screen;
    if (selected) navigationButton.setAttribute('aria-current', 'page');
    else navigationButton.removeAttribute('aria-current');
  }
  renderPersona();
  if (state.screen === 'work') view.replaceChildren(...myWork());
  else if (state.screen === 'checks') view.replaceChildren(...checksView());
  else if (state.screen === 'followups') view.replaceChildren(...followups());
  else {
    const page = document.querySelector('#guide-page').content.cloneNode(true);
    view.replaceChildren(page);
    showDesignChoice('question');
    showDesignChoice('branch');
  }
}

function showDesignChoice(group) {
  for (const control of view.querySelectorAll(`[data-design-choice="${group}"]`)) {
    const target = control.getAttribute('aria-controls');
    const active = target === state.designChoices[group];
    control.setAttribute('aria-pressed', String(active));
    document.getElementById(target).hidden = !active;
  }
}

function selectScreen(screen) {
  if (state.busy || screen === state.screen || (screen === 'checks' && checksNav.hidden)) return;
  state.selectedId = null;
  if (screen === 'guide') state.guideSource = null;
  state.screen = screen;
  render();
  window.scrollTo(0, 0);
}

async function openGuideTarget(control) {
  if (state.busy) return;
  const {userId, requestId, screen = 'work', workTab = 'reviews', waiting} = guideTargets[control.dataset.demoTarget];
  const source = control.id;
  const openTarget = () => {
    state.guideSource = source;
    state.screen = screen;
    state.workTab = workTab;
    state.selectedId = requestId || null;
  };
  if (state.workspace.actor.id === userId) {
    openTarget();
    render();
  } else {
    await mutate('/api/session', 'POST', {userId}, {
      beforeRender: openTarget,
      success: () => `Viewing work as ${state.workspace.actor.name}.`,
    });
  }
  if (state.guideSource !== source) return;
  const request = requestId && view.querySelector(`[data-request-id="${requestId}"]`);
  if (requestId && !request) {
    notify(waiting || 'This sample request is currently unavailable.');
  }
  const detail = request && view.querySelector('#request-detail');
  (detail || document.querySelector('#main')).focus({preventScroll: true});
  if (detail && matchMedia('(max-width: 740px)').matches) detail.scrollIntoView({block: 'start'});
  else window.scrollTo(0, 0);
}

function openRequest(requestId, scrollOnMobile = false) {
  state.selectedId = requestId;
  render();
  if (scrollOnMobile && matchMedia('(max-width: 740px)').matches) {
    const detail = document.querySelector('#request-detail');
    detail?.focus({preventScroll: true});
    detail?.scrollIntoView({block: 'start'});
  }
}

function myWork() {
  const {actor, requests} = state.workspace;
  const submissions = requests.filter(request => request.submitterId === actor.id);
  const reviews = requests.filter(request => request.evidence.length && (
    request.primaryReviewerId === actor.id || request.activeReviewerId === actor.id ||
    (request.exceptionReviewerId === actor.id && request.history.some(event => event.actorId === actor.id))
  ));
  const submissionCount = submissions.filter(request => mayAct(request, 'submit')).length;
  const reviewCount = reviews.filter(isReview).length;
  const tabs = el('div', {class: 'work-tabs', role: 'group', 'aria-label': 'Work queues'},
    workTab('reviews', 'My reviews', reviewCount),
    workTab('submissions', 'My submissions', submissionCount));
  const showingReviews = state.workTab === 'reviews';
  const items = (showingReviews ? reviews : submissions)
    .sort((a, b) => byAttention(a, b, showingReviews ? isReview : request => mayAct(request, 'submit')));
  const count = showingReviews ? reviewCount : submissionCount;
  return [
    heading('My work', 'Review evidence and track what you owe.'),
    tabs,
    workspaceGrid(items, showingReviews ? 'Review queue' : 'Submission queue', `${count} to do`,
      showingReviews ? 'No reviews assigned' : 'No submissions assigned',
      showingReviews ? 'Evidence will appear here when a review is assigned to you.' : 'Evidence requests assigned to you will show up here.'),
  ];
}

function workTab(tab, title, count) {
  return el('button', {
    type: 'button', class: 'work-tab', 'data-work-tab': tab, 'aria-pressed': String(state.workTab === tab),
    'aria-label': `${title}, ${count} to do`,
    onclick: () => {
      if (state.busy) return;
      state.workTab = tab;
      state.selectedId = null;
      render();
      document.querySelector(`[data-work-tab="${tab}"]`)?.focus();
    },
  }, title, el('span', {class: 'count', 'aria-hidden': 'true'}, count));
}

function followups() {
  const outstanding = state.workspace.requests.filter(request =>
    request.atRisk || request.overdue || ['changes_requested', 'exception_review'].includes(request.state));
  outstanding.sort((a, b) => byAttention(a, b, request => request.allowedActions.length > 0));
  return [
    heading('Follow-ups', 'See exceptions, overdue requests, and corrections in progress.'),
    workspaceGrid(outstanding, 'Unresolved items', `${outstanding.length} open`, 'Nothing to follow up',
      'Exceptions, overdue requests, and returned evidence will appear here.'),
  ];
}

function checksView() {
  const {checks, requests, actor} = state.workspace;
  const issued = requests.filter(request => request.ownerId === actor.id)
    .sort((a, b) => (b.createdAt || '').localeCompare(a.createdAt || ''));
  const cards = checks.length
    ? el('div', {class: 'check-list'}, checks.map(checkCard))
    : el('section', {class: 'panel check-list'}, empty('No checks of your own', 'Create a reusable check to issue an evidence request.'));
  return [
    heading('Checks', 'Set evidence requirements, reviewer assignments, and routing.',
      button('New check', () => checkForm(), 'button-primary')),
    cards,
    el('h2', {class: 'section-label'}, 'Issued requests'),
    workspaceGrid(issued, 'Requests you own', `${issued.length} issued`, 'No requests issued',
      'Use a check to assign an evidence request with a due date.'),
  ];
}

function checkCard(check) {
  return el('article', {class: 'panel check-card'},
    el('h2', {}, check.name),
    el('p', {class: 'muted'}, check.description || check.instructions),
    el('dl', {},
      el('dt', {}, 'Submitter'), el('dd', {}, userName(check.submitterId)),
      el('dt', {}, 'Primary reviewer'), el('dd', {}, userName(check.primaryReviewerId)),
      el('dt', {}, 'Second reviewer'), el('dd', {}, userName(check.exceptionReviewerId)),
      el('dt', {}, 'Second review rule'), el('dd', {}, routingLabels[check.routing])),
    el('div', {class: 'actions'},
      button('Issue request', () => issueForm(check), 'button-primary'),
      button('Edit check', () => checkForm(check))));
}

function workspaceGrid(items, label, countLabel, emptyTitle, emptyCopy) {
  if (!items.length) return el('section', {class: 'panel'}, empty(emptyTitle, emptyCopy));
  const selected = items.find(request => request.id === state.selectedId) || items[0];
  state.selectedId = selected.id;
  return el('div', {class: 'workspace-grid'},
    el('section', {class: 'panel queue-panel', 'aria-label': label},
      el('header', {class: 'queue-header'}, el('h3', {}, label), el('p', {}, countLabel)),
      el('ul', {class: 'queue'}, items.map(request => queueRow(request, request.id === selected.id)))),
    requestDetail(selected));
}

function queueRow(request, selected) {
  const secondary = state.screen === 'followups' ? userName(request.nextActorId) : request.name;
  return el('li', {},
    el('button', {
      type: 'button', class: 'queue-entry', 'data-request-id': request.id, 'aria-pressed': String(selected),
      onclick: () => {
        if (state.busy) return;
        openRequest(request.id, true);
        const entry = document.querySelector(`[data-request-id="${CSS.escape(request.id)}"]`);
        if (!matchMedia('(max-width: 740px)').matches) entry?.focus();
      },
    },
    el('strong', {}, request.subject || request.name),
    el('span', {class: 'queue-entry-meta'},
      el('span', {}, secondary),
      dueDate(request) && el('span', {}, `Due ${formatDate(dueDate(request))}`) || null),
    el('span', {class: 'queue-entry-meta queue-entry-status'}, statusBadges(request))));
}

function fact(label, value) {
  return el('div', {}, el('dt', {}, label), el('dd', {}, value));
}

function requestDetail(request) {
  const active = request.evidence.find(version => version.id === request.activeEvidenceId)
    || request.evidence[0];
  const followup = followupNotice(request);
  const content = el('div', {class: 'detail-content'},
    followup,
    el('section', {class: 'requirements', 'aria-label': 'What to check'},
      el('h3', {}, 'Evidence requirements'), el('p', {}, request.instructions)),
    active ? evidenceSection(request, active) : emptyEvidence(),
    actionSection(request, active),
    routeSection(request),
    historySection(request.history),
  );
  return el('article', {class: 'panel', id: 'request-detail', tabindex: '-1', 'aria-label': 'Request details'},
    el('header', {class: 'detail-head'},
      el('div', {class: 'badge-row'}, statusBadges(request),
        request.impact === 'high' ? badge('High impact', 'amber') : null),
      el('h2', {}, request.subject || request.name),
      request.subject !== request.name && el('p', {class: 'muted'}, request.name) || null,
      el('dl', {class: 'detail-facts'},
        fact('Submitter', userName(request.submitterId)),
        fact('Next owner', userName(request.nextActorId)),
        fact(request.state === 'changes_requested' ? 'Correction due' : 'Evidence due', formatDate(dueDate(request)))),
      request.nextAction ? el('p', {class: 'action-hint'}, request.nextAction) : null),
    content);
}

function routeSection(request) {
  const second = request.exceptionReviewerId;
  return el('details', {class: 'route-details'},
    el('summary', {}, 'Review route'),
    el('dl', {class: 'detail-facts'},
      fact('Primary reviewer', userName(request.primaryReviewerId)),
      second ? fact('Second reviewer', userName(second)) : null,
      fact('Second review rule', routingLabels[request.routing])));
}

function followupNotice(request) {
  if (request.state !== 'changes_requested') return null;
  const event = [...request.history].reverse().find(item => /change|return|flag/i.test(item.kind || ''));
  return el('div', {class: 'detail-notice'},
    el('strong', {}, 'Correction requested'),
    event?.message || `Waiting for an updated upload from ${userName(request.submitterId)}.`);
}

function emptyEvidence() {
  return el('section', {}, el('h3', {}, 'Evidence'), el('p', {class: 'muted'}, 'No evidence uploaded yet.'));
}

function evidenceSection(request, active) {
  const isWillow = request.id === 'willow-renewal';
  const text = ['text/plain', 'text/csv'].includes(active.mimeType) ? loadEvidenceText(active) : null;
  const preview = evidencePreview(active, text);
  const older = request.evidence.filter(version => version.id !== active.id).sort((a, b) => b.version - a.version);
  const olderEvidence = older.length ? el('details', {class: 'versions'},
    el('summary', {}, `Previous versions (${older.length})`),
    el('ul', {}, older.map(version => el('li', {},
      `Version ${version.version} · `, evidenceLink(version, version.filename))))) : null;
  return el('section', {},
    el('h3', {}, 'Evidence'),
    el('div', {class: 'file-card'},
      el('div', {class: 'file-bar'},
        el('span', {class: 'file-symbol', 'aria-hidden': 'true'}, el('span', {class: 'icon icon-checks'})),
        el('div', {}, el('strong', {}, active.filename),
          el('span', {class: 'muted'}, `Version ${active.version} · ${formatDate(active.createdAt)} · ${formatSize(active.size)}`)),
        evidenceLink(active, 'Open file ↗')),
      isWillow ? willowPeriodCheck(active, text) : null,
      isWillow && preview ? el('details', {class: 'file-fold'},
        el('summary', {}, 'Preview full file'), preview) : preview),
    active.note ? el('p', {class: 'evidence-note multiline'}, active.note) : null,
    olderEvidence);
}

function evidenceLink(evidence, label) {
  return el('a', {href: evidence.url, target: '_blank', rel: 'noopener'}, label);
}

function formatSize(bytes) {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`;
}

function loadEvidenceText(evidence) {
  return fetch(evidence.url).then(response => {
    if (!response.ok) throw new Error('Evidence unavailable');
    return response.text();
  });
}

function displayPeriod({start, end}) {
  const formatter = new Intl.DateTimeFormat('en-US', {
    month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
  });
  const dates = [new Date(start + 'T00:00:00Z'), new Date(end + 'T00:00:00Z')];
  return formatter.formatRange(...dates);
}

function willowPeriodCheck(evidence, text) {
  const result = el('div', {class: 'period-result', role: 'status'});
  const section = el('section', {class: 'period-check', 'aria-label': 'Coverage period check'},
    el('h3', {}, 'Coverage period check'), result);

  function show(label, tone, found, source) {
    result.replaceChildren(
      badge(label, tone),
      el('dl', {class: 'period-dates'},
        fact('Expected', displayPeriod(WILLOW_PERIOD)),
        fact('Found in file', found)),
    );
    if (source) result.append(source);
  }

  if (evidence.mimeType !== 'text/plain') {
    show('Manual review needed', 'amber', 'Open the file to check coverage.');
    return section;
  }

  show('Checking coverage…', 'neutral', 'Reading file');
  text.then(contents => {
    const coverage = checkWillowCoverage(contents);
    if (!coverage) {
      show('Manual review needed', 'amber', 'No clear coverage period');
      return;
    }
    show(coverage.coversExpected ? 'Covers required period' : 'Period mismatch',
      coverage.coversExpected ? 'green' : 'red', displayPeriod(coverage),
      el('p', {class: 'period-source'},
        el('span', {}, 'Source · line ' + coverage.lineNumber),
        el('code', {}, coverage.sourceLine)));
  }).catch(() => show('Manual review needed', 'amber', 'File could not be read'));
  return section;
}

function evidencePreview(evidence, text) {
  let body;
  if (['image/jpeg', 'image/png'].includes(evidence.mimeType)) {
    body = el('img', {src: evidence.url, alt: `Preview of ${evidence.filename}`});
  } else if (evidence.mimeType === 'application/pdf') {
    body = el('iframe', {src: evidence.url, title: `Preview of ${evidence.filename}`, loading: 'lazy'});
  } else if (text) {
    body = el('pre', {tabindex: '0', 'aria-label': `Preview of ${evidence.filename}`}, 'Loading preview…');
    text.then(contents => {
      body.textContent = contents.length > 16000
        ? `${contents.slice(0, 16000)}\n… Open the file to see the full contents.` : contents;
    }).catch(() => {
      body.textContent = 'Preview unavailable. Open the file to try again.';
    });
  } else {
    return null;
  }
  return el('div', {class: 'file-preview'}, body);
}

function actionSection(request, active) {
  if (mayAct(request, 'submit')) {
    const label = active ? 'Upload corrected evidence' : 'Upload evidence';
    return el('div', {class: 'actions'}, button(label, () => uploadForm(request), 'button-primary'));
  }
  if (!mayAct(request, 'approve')) return null;
  const hasSecondStage = request.state === 'primary_review' && request.exceptionReviewerId && request.routing !== 'none';
  const approvingHandsOff = hasSecondStage && (
    request.atRisk || request.routing === 'always' || (request.routing === 'high_impact' && request.impact === 'high'));
  const approvalLabel = approvingHandsOff ? `Approve and send to ${firstName(request.exceptionReviewerId)}` : 'Approve evidence';
  const flagLabel = hasSecondStage ? 'Flag and escalate' : 'Flag as risky';
  const approve = button(approvalLabel, () => approveEvidence(request), 'button-primary');
  const actions = [
    approve,
    mayAct(request, 'request_changes') ? button('Request changes', () => decisionForm(request, 'request_changes')) : null,
    mayAct(request, 'flag') ? button(flagLabel, () => decisionForm(request, 'flag'), 'button-warn') : null,
  ];
  return el('section', {}, el('div', {class: 'actions'}, actions),
    hasSecondStage && !approvingHandsOff
      ? el('p', {class: 'action-hint'}, `Flagged evidence goes to ${userName(request.exceptionReviewerId)} for a second review.`) : null);
}

function historySection(events) {
  const timeline = [...events].reverse();
  return el('details', {class: 'history', open: true},
    el('summary', {}, 'Activity history'),
    timeline.length ? el('ol', {class: 'timeline'}, timeline.map(event =>
      el('li', {},
        el('p', {}, event.message),
        el('time', {datetime: event.createdAt}, `${userName(event.actorId)} · ${formatDate(event.createdAt)}`))))
      : el('p', {class: 'muted'}, 'No activity recorded yet.'));
}

async function refresh() {
  state.workspace = await api('/api/workspace');
  render();
}

async function mutate(path, method, payload, {beforeRender, success, onError} = {}) {
  if (state.busy) return;
  state.busy = true;
  view.setAttribute('aria-busy', 'true');
  persona.disabled = true;
  const dialogButtons = Array.from(dialog.querySelectorAll('button'));
  dialogButtons.forEach(control => { control.disabled = true; });
  try {
    const result = await api(path, method, payload);
    if (beforeRender) beforeRender(result);
    if (dialog.open) dialog.close();
    await refresh();
    notify(typeof success === 'function' ? success() : success || 'Saved.');
  } catch (error) {
    if (onError && dialog.open) onError(error.message);
    else notify(error.message, true);
    if (dialog.open === false) await refresh().catch(() => {});
  } finally {
    state.busy = false;
    persona.disabled = false;
    dialogButtons.forEach(control => { control.disabled = false; });
    view.removeAttribute('aria-busy');
  }
}

function decisionPayload(request, action, note = '', date = '') {
  return {action, note, dueDate: date || undefined, evidenceId: request.activeEvidenceId, stepId: request.currentStepId};
}

function decisionPath(request) {
  return `/api/requests/${encodeURIComponent(request.id)}/decisions`;
}

function approveEvidence(request) {
  return mutate(decisionPath(request), 'POST', decisionPayload(request, 'approve'), {
    success: () => {
      const latest = state.workspace.requests.find(item => item.id === request.id);
      return latest?.state === 'exception_review'
        ? `Primary review recorded. Sent to ${userName(latest.activeReviewerId)}.`
        : 'Evidence approved.';
    },
  });
}

function showDialog(title, copy, content) {
  dialog.replaceChildren(el('div', {class: 'dialog-content'},
    el('h2', {id: 'dialog-title'}, title), copy ? el('p', {}, copy) : null, content));
  if (!dialog.open) dialog.showModal();
}

function formDialog(title, copy, fields, submitLabel, submit) {
  const error = el('p', {class: 'error form-error', role: 'alert'});
  const form = el('form', {class: 'form'}, fields, error,
    el('div', {class: 'dialog-actions'},
      button('Cancel', () => dialog.close()),
      el('button', {type: 'submit', class: 'button button-primary'}, submitLabel)));
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (state.busy) return;
    error.textContent = '';
    const submitButton = form.querySelector('[type="submit"]');
    submitButton.disabled = true;
    try {
      await submit(new FormData(form), message => { error.textContent = message; }, () => dialog.open && form.isConnected);
    } catch (problem) {
      error.textContent = problem.message;
    } finally {
      submitButton.disabled = false;
    }
  });
  showDialog(title, copy, form);
}

function field(label, input, help) {
  return el('label', {class: 'field'}, label, input, help ? el('small', {}, help) : null);
}

function textInput(name, value = '', options = {}) {
  return el('input', {type: 'text', name, value, ...options});
}

function textArea(name, value = '', options = {}) {
  return el('textarea', {name, ...options}, value);
}

function selectInput(name, options, current, required = true) {
  const select = el('select', {name, required}, options.map(([value, label]) => el('option', {value}, label)));
  select.value = current;
  return select;
}

function decisionForm(request, action) {
  const isFlag = action === 'flag';
  const escalate = isFlag && request.state === 'primary_review' && request.exceptionReviewerId && request.routing !== 'none';
  const label = escalate ? 'Flag and escalate' : isFlag ? 'Flag and request changes' : 'Request changes';
  const explanation = escalate
    ? `This opens a risk and sends the evidence to ${userName(request.exceptionReviewerId)}.`
    : `Tell ${userName(request.submitterId)} what needs to change and when to send the correction.`;
  const fields = [
    field('Reason', textArea('note', '', {required: true, maxlength: 1500, placeholder: 'Describe what the evidence is missing.'})),
    escalate ? null : field('Correction due', el('input', {name: 'dueDate', type: 'date', required: true, value: dateAfter(2), min: dateAfter(1)})),
  ];
  formDialog(label, explanation, fields, label, (values, onError) =>
    mutate(decisionPath(request), 'POST', decisionPayload(request, action, values.get('note'), values.get('dueDate')), {
      onError,
      success: escalate ? `Flagged and sent to ${userName(request.exceptionReviewerId)}.` : 'Correction requested.',
    }));
}

const fileTypes = {
  pdf: 'application/pdf', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg',
  txt: 'text/plain', log: 'text/plain', csv: 'text/csv',
};

function readBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener('load', () => resolve(String(reader.result).split(',')[1]));
    reader.addEventListener('error', () => reject(new Error('The selected file could not be read.')));
    reader.readAsDataURL(file);
  });
}

function uploadForm(request) {
  const hasEvidence = request.evidence.length > 0;
  const samples = {
    'orchid-renewal': 'orchid-december-renewal.txt',
    'willow-renewal': 'willow-december-renewal.txt',
  };
  const sampleName = Object.hasOwn(samples, request.id) ? samples[request.id] : null;
  const fileInput = el('input', {
    type: 'file', name: 'file', required: true, accept: '.pdf,.png,.jpg,.jpeg,.txt,.log,.csv',
  });
  const sampleToggle = el('input', {type: 'checkbox', name: 'sample'});
  sampleToggle.addEventListener('change', () => {
    fileInput.disabled = sampleToggle.checked;
  });
  formDialog(hasEvidence ? 'Upload corrected evidence' : 'Upload evidence',
    hasEvidence ? 'The updated file starts a new review. Earlier versions stay in the history.' : request.instructions,
    [
      field('Evidence file', fileInput, 'PDF, PNG, JPEG, TXT, LOG, or CSV. Up to 5 MB.'),
      sampleName ? el('label', {class: 'sample-option'}, sampleToggle, 'Use the bundled December evidence') : null,
      field('Evidence note', textArea('note', '', {maxlength: 1500, placeholder: 'What does the evidence cover?'})),
    ], 'Submit evidence',
    async (values, onError, isCurrent) => {
      let file = values.get('file');
      if (sampleName && values.has('sample')) {
        const response = await fetch(`/samples/${sampleName}`);
        if (!response.ok) throw new Error('The sample is unavailable. You can upload an evidence file instead.');
        file = new File([await response.blob()], sampleName);
      }
      const mimeType = fileTypes[file.name.split('.').at(-1).toLowerCase()];
      if (!mimeType) throw new Error('Select a PDF, PNG, JPEG, TXT, LOG, or CSV file.');
      if (!file.size || file.size > 5 * 1024 * 1024) throw new Error('Select a non-empty file up to 5 MB.');
      const data = await readBase64(file);
      if (!isCurrent()) return;
      await mutate(`/api/requests/${encodeURIComponent(request.id)}/evidence`, 'POST',
        {filename: file.name, mimeType, note: values.get('note'), data}, {onError, success: 'Evidence submitted for review.'});
    });
}

function personOptions() {
  return [['', 'Select a person'], ...state.workspace.users.map(user => [user.id, user.name])];
}

function checkForm(check) {
  const people = personOptions();
  const route = selectInput('routing', Object.entries(routingLabels), check?.routing || 'flagged');
  const exception = selectInput('exceptionReviewerId', people, check?.exceptionReviewerId || '');
  const exceptionField = field('Second reviewer', exception);
  function setExceptionVisibility() {
    exceptionField.hidden = route.value === 'none';
    exception.disabled = route.value === 'none';
    exception.required = !exception.disabled;
  }
  route.addEventListener('change', setExceptionVisibility);
  setExceptionVisibility();
  formDialog(check ? 'Edit check' : 'New check',
    check ? 'Updates apply to requests issued after this change.' : 'Create a reusable check, then issue requests against it.',
    [
      field('Check name', textInput('name', check?.name, {required: true, maxlength: 120, placeholder: 'Vendor renewal evidence'})),
      field('Description (optional)', textInput('description', check?.description, {maxlength: 280})),
      field('Evidence requirements', textArea('instructions', check?.instructions, {required: true, maxlength: 1500})),
      el('div', {class: 'field-row'},
        field('Submitter', selectInput('submitterId', people, check?.submitterId || '')),
        field('Primary reviewer', selectInput('primaryReviewerId', people, check?.primaryReviewerId || ''))),
      el('div', {class: 'field-row'}, field('Second review rule', route), exceptionField),
    ], 'Save check',
    (values, onError) => {
      const payload = Object.fromEntries(values);
      if (payload.submitterId === payload.primaryReviewerId ||
          payload.exceptionReviewerId === payload.submitterId ||
          payload.exceptionReviewerId === payload.primaryReviewerId) {
        throw new Error('Choose different people for submission and each review stage.');
      }
      return mutate(check ? `/api/checks/${encodeURIComponent(check.id)}` : '/api/checks',
        check ? 'PUT' : 'POST', payload, {onError, success: check ? 'Check updated.' : 'Check created. You can now issue a request.'});
    });
}

function issueForm(check) {
  formDialog('Issue request', `Assign evidence for ${check.name} to ${userName(check.submitterId)}.`,
    [
      field('Request title', textInput('subject', '', {required: true, maxlength: 160, placeholder: 'Willow Labs · December renewal'})),
      el('div', {class: 'field-row'},
        field('Evidence due', el('input', {name: 'dueDate', type: 'date', required: true, value: dateAfter(7)})),
        field('Impact', selectInput('impact', [['standard', 'Standard'], ['high', 'High impact']], 'standard'))),
    ], 'Issue request',
    (values, onError) => mutate(`/api/checks/${encodeURIComponent(check.id)}/requests`, 'POST', Object.fromEntries(values), {
      onError,
      beforeRender: result => { state.selectedId = result.id; },
      success: `Request issued to ${userName(check.submitterId)}.`,
    }));
}

function demoGuide() {
  if (state.busy) return;
  showDialog('Demo guide', 'Use the identity switcher to follow work as it moves between people.',
    el('div', {},
      el('ol', {},
        el('li', {}, el('strong', {}, 'Mixed role. '), 'Start as Alex. Open My reviews to decide someone else’s evidence or My submissions to upload evidence you owe.'),
        el('li', {}, el('strong', {}, 'Exception review. '), 'Switch to Priya and flag evidence that misses a requirement. Switch to Sam to review the risk or request a correction.'),
        el('li', {}, el('strong', {}, 'Configure a check. '), 'Switch to Dana. Open Checks to edit the review route or issue another request.')),
      el('div', {class: 'dialog-actions'}, button('Done', () => dialog.close(), 'button-primary'))));
}

async function start() {
  try {
    await refresh();
  } catch (error) {
    view.replaceChildren(
      el('p', {class: 'error-banner', role: 'alert'}, `Evidence Desk did not load. ${error.message}`),
      button('Try again', start));
  }
}

for (const navigationButton of document.querySelectorAll('[data-view]')) {
  navigationButton.addEventListener('click', () => selectScreen(navigationButton.dataset.view));
}
document.querySelector('#guide-button').addEventListener('click', demoGuide);
view.addEventListener('click', event => {
  const target = event.target.closest('[data-demo-target]');
  if (target) openGuideTarget(target);
  const choice = event.target.closest('[data-design-choice]');
  if (choice) {
    const group = choice.dataset.designChoice;
    state.designChoices[group] = choice.getAttribute('aria-controls');
    showDesignChoice(group);
  }
});
guideReturn.addEventListener('click', () => {
  if (state.busy || !state.guideSource) return;
  const source = state.guideSource;
  selectScreen('guide');
  const control = document.getElementById(source);
  control?.focus({preventScroll: true});
  control?.scrollIntoView({block: 'center'});
});
document.querySelector('.brand').addEventListener('click', event => {
  event.preventDefault();
  selectScreen('guide');
});
persona.addEventListener('change', () => {
  mutate('/api/session', 'POST', {userId: persona.value}, {
    beforeRender: () => {
      state.selectedId = null;
      state.workTab = 'reviews';
    },
    success: () => `Viewing work as ${state.workspace.actor.name}.`,
  });
});
dialog.addEventListener('cancel', event => {
  if (state.busy) event.preventDefault();
});
start();
