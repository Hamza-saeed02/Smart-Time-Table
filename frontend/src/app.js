const $ = (id) => document.getElementById(id);
const penaltyLabels = {
  gaps: 'Student gaps', consecutive_lectures: 'Consecutive lectures',
  teacher_preferences: 'Teacher time preferences', spread: 'Spread across days',
  teacher_workload: 'Daily teacher workload', late_lectures: 'Lectures in last slots',
  room_changes: 'Room changes',
};
const algorithmLabels = { initial: 'Initial scheduler', ga: 'Genetic Algorithm', sa: 'Simulated Annealing' };
const dayNames = { Mon: 'Monday', Tue: 'Tuesday', Wed: 'Wednesday', Thu: 'Thursday', Fri: 'Friday', Sat: 'Saturday', Sun: 'Sunday' };
let model = { profiles: [], active: null, timetables: [] };
let current = null;
let busy = false;
let editing = null;

async function request(path, body) {
  const options = body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || `Request failed (${response.status})`);
  return value;
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function options(id, items, selected) {
  const select = $(id);
  select.replaceChildren(...items.map(([value, label]) => new Option(label, value)));
  if (selected !== undefined && items.some(([value]) => String(value) === String(selected))) {
    select.value = selected;
  }
}

function announce(message, error = false) {
  const notice = $('notice');
  notice.textContent = message;
  notice.hidden = !message;
  notice.classList.toggle('error', error);
}

function screen(profiles) {
  $('run-screen').hidden = profiles;
  $('profiles-screen').hidden = !profiles;
  for (const [id, selected] of [['nav-run', !profiles], ['nav-profiles', profiles]]) {
    $(id).classList.toggle('current', selected);
    if (selected) $(id).setAttribute('aria-current', 'page');
    else $(id).removeAttribute('aria-current');
  }
}

function refreshButtons() {
  const cannotRun = busy || !$('section').value;
  $('generate').disabled = cannotRun;
  $('repair').disabled = cannotRun;
  $('load-revision').disabled = !$('revision-list').value;
}

function sectionOptions(semester, currentSection) {
  const rows = (model.active?.groups ?? []).filter((row) => row.programme_id === $('programme').value && row.semester === Number(semester));
  options('section', rows.map((row) => [row.id, row.label]), currentSection);
  refreshButtons();
}

function semesterOptions(selected, section) {
  const rows = (model.active?.groups ?? []).filter((row) => row.programme_id === $('programme').value && Number.isInteger(row.semester));
  const semesters = [...new Set(rows.map((row) => row.semester))].sort((left, right) => left - right);
  const first = semesters.find((semester) => semester > 0) ?? semesters[0];
  options('semester', semesters.map((number) => [number, `Semester ${number}`]), selected ?? first);
  sectionOptions($('semester').value, section);
}

function profileOptions(preferred) {
  const institutions = new Map(model.profiles.map((row) => [row.institution_id, row.institution_name]));
  options('institution', [...institutions], preferred?.institution_id ?? model.active?.profile.institution_id);
  termOptions(preferred?.profile_id ?? model.active?.profile.profile_id);
}

function termOptions(selected) {
  const profiles = model.profiles.filter((row) => row.institution_id === $('institution').value);
  options('profile-list', profiles.map((row) => [row.profile_id, `${row.term_label}${row.is_default ? ' · Default' : ''}`]), selected);
  showProfileInfo();
}

function showProfileInfo() {
  const row = model.profiles.find((profile) => profile.profile_id === $('profile-list').value);
  $('selected-profile-info').textContent = row
    ? `${row.profile_id} · Configuration revision ${row.revision}${model.active?.profile.profile_id === row.profile_id ? ' · Active' : ''}`
    : 'No profiles saved. Import one to start.';
  for (const id of ['use-profile', 'default-profile', 'edit-profile', 'delete-profile']) $(id).disabled = !row;
  $('delete-profile').disabled = !row || row.is_default;
  if (editing !== row?.profile_id) $('profile-editor').hidden = true;
}

function renderRevisions(preferred) {
  const rows = model.timetables.filter((row) => !row.damaged);
  const items = rows.map((row) => [row.id, `${row.label} · r${row.revision} · ${algorithmLabels[row.algorithm]}`]);
  options('revision-list', [['', rows.length ? 'Choose a revision' : 'No saved revisions'], ...items], preferred);
  const baseline = $('baseline').value;
  options('baseline', [['', 'Published timetable'], ...items.filter(([id]) => rows.find((row) => row.id === id).profile_revision === model.active?.profile.revision)], baseline);
  refreshButtons();
}

function configureWeights(weights) {
  const fields = Object.entries(weights ?? {}).map(([name, value]) => {
    const label = element('label', penaltyLabels[name]);
    const input = element('input');
    input.type = 'number';
    input.step = 'any';
    input.min = '0';
    input.max = '10000';
    input.required = true;
    input.value = value;
    input.dataset.penalty = name;
    label.append(input);
    return label;
  });
  $('weight-fields').replaceChildren(...fields);
}

function setState(data) {
  const previous = model.active?.profile;
  const chosen = model.profiles.find((row) => row.profile_id === $('profile-list').value);
  const same = previous?.profile_id === data.active?.profile.profile_id;
  model = data;
  const active = model.active?.profile;
  $('profile-context').textContent = active ? `${active.institution_name} — ${active.term_label}` : 'No active profile';
  $('profile-revision').textContent = active ? `Configuration revision ${active.revision}${active.is_default ? ' · Default profile' : ''}` : 'Choose or import one in Profiles.';
  const selection = data.selection?.profile_id === active?.profile_id ? data.selection : null;
  options('programme', (active?.programmes ?? []).map((name) => [name, name]), selection?.programme_id);
  semesterOptions(selection?.semester, selection?.section_id);
  if (!same || previous?.revision !== active?.revision) configureWeights(data.active?.weights);
  if (!same) {
    current = null;
    $('results').hidden = true;
    $('save-form').hidden = true;
    $('week-of').value = '';
    $('exception-kind').value = '';
  }
  options('exception-period', (model.active?.periods ?? []).map((row) => [row.id, `${row.weekday} ${row.start}–${row.end}`]));
  exceptionOptions();
  profileOptions(chosen);
  renderRevisions(same ? $('revision-list').value : undefined);
}

function solverOptions() {
  const algorithm = $('algorithm').value;
  for (const [selector, shown] of [['[data-search]', algorithm !== 'initial'], ['[data-ga]', algorithm === 'ga'], ['[data-sa]', algorithm === 'sa']]) {
    for (const label of document.querySelectorAll(selector)) {
      label.hidden = !shown;
      label.querySelector('input').disabled = !shown;
    }
  }
  $('iteration-label').textContent = algorithm === 'ga' ? 'Generations' : 'Annealing steps';
}

function exceptionOptions() {
  const kind = $('exception-kind').value;
  const rows = kind === 'teacher' ? (model.active?.teachers ?? []).map((row) => [row.id, row.label])
    : (model.active?.rooms ?? []).map((code) => [code, code]);
  options('exception-id', rows, $('exception-id').value);
  for (const label of document.querySelectorAll('[data-exception]')) label.hidden = !kind;
}

const number = (value) => Number(value).toFixed(3);

function metric(label, value) {
  const box = element('div', undefined, 'metric');
  box.append(element('span', label), element('strong', value));
  return box;
}

function findingList(title, rows) {
  const section = element('section');
  section.append(element('h3', title));
  const list = element('ul', undefined, 'findings');
  for (const text of rows.length ? rows : ['None']) list.append(element('li', text));
  section.append(list);
  return section;
}

function renderValidation(result) {
  const text = (issue) => [issue.code, issue.message, ...(issue.block_ids ?? []), issue.resource_id, ...(issue.source_cells ?? [])].filter(Boolean).join(' · ');
  const changes = (rows) => rows.map((row) => `${row.block_id} ${row.field}: ${row.before} → ${row.after}${row.source_cell ? ` (${row.source_cell})` : ''}`);
  $('validation').replaceChildren(
    findingList('Hard conflicts', result.validation.hard_violations.map(text)),
    findingList('Data-quality warnings', result.validation.warnings.map(text)),
    findingList('Placement failures', result.failures.map((row) => row.message)),
    findingList('Mandatory corrections', changes(result.changes?.mandatory_corrections ?? [])),
    findingList('Optional changes', changes(result.changes?.optional_changes ?? [])),
  );
  $('validation-panel').open = result.status !== 'COMPLETE';
}

function table(headers, rows) {
  const grid = element('table');
  const head = element('thead');
  const line = element('tr');
  line.append(...headers.map((value) => element('th', value)));
  head.append(line);
  const body = element('tbody');
  for (const values of rows) {
    const row = element('tr');
    row.append(...values.map((value) => element('td', value)));
    body.append(row);
  }
  grid.append(head, body);
  return grid;
}

function renderScores(result) {
  $('convergence').replaceChildren();
  if (!result.score) {
    $('scores').replaceChildren(element('p', 'No feasible timetable was available to score.', 'hint'));
    return;
  }
  const rows = Object.entries(result.score.penalties).map(([name, value]) => [
    penaltyLabels[name], number(value.raw), number(value.bound), value.weight, number(value.weighted),
  ]);
  $('scores').replaceChildren(
    table(['Penalty', 'Raw', 'Normalizer', 'Weight', 'Weighted'], rows),
    element('p', `Teacher preferences supplied for ${result.score.preference_teachers_known}/${result.score.teaching_teachers} teachers. Search: ${number(result.search_seconds)} s, ${result.evaluations} scored or validated candidates.`, 'hint'),
  );
  if (result.progress.length > 1) {
    const scores = result.progress.map((step) => step.objective);
    const min = Math.min(...scores), max = Math.max(...scores);
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 640 146');
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', 'Best feasible objective by step; lower is better');
    svg.classList.add('score-chart');
    const line = document.createElementNS(svg.namespaceURI, 'polyline');
    line.setAttribute('points', scores.map((score, index) => `${25 + 590 * index / (scores.length - 1)},${117 - 87 * (max === min ? .5 : (score - min) / (max - min))}`).join(' '));
    line.setAttribute('stroke', '#155e51');
    line.setAttribute('stroke-width', '2.4');
    line.setAttribute('fill', 'none');
    svg.append(line);
    $('convergence').append(svg, element('p', `Best objective from step 0 to ${result.progress.at(-1).step}: ${number(scores[0])} → ${number(scores.at(-1))}.`, 'hint'));
  }
}

function renderCurriculum(result) {
  $('curriculum-panel').hidden = !result.curriculum;
  if (!result.curriculum) return;
  const { matched, missing, additional, reviews, elective_resolved, elective_unresolved } = result.curriculum;
  const describe = (rows) => rows.map((row) => [row.course_code ?? row.actual_course_code, row.title, row.detail].filter(Boolean).join(' · '));
  $('curriculum').replaceChildren(
    element('p', `${matched.length} matched; ${elective_resolved.length} electives resolved.`, 'hint'),
    findingList('Missing', describe(missing)), findingList('Additional', describe(additional)),
    findingList('Needs review', describe([...reviews, ...elective_unresolved])),
  );
}

function renderGrid() {
  if (!current) return;
  const group = $('filter-group').value;
  const teacher = $('filter-teacher').value;
  const selected = current.rows.filter((row) => (!group || row.group_ids.includes(group)) && (!teacher || row.teacher_ids.includes(teacher)));
  const columns = [];
  for (const [day, name] of Object.entries(dayNames)) {
    const meetings = selected.filter((row) => row.weekday === day);
    if (!meetings.length) continue;
    const panel = element('section', undefined, 'day');
    panel.append(element('h3', meetings[0].date ? `${name} · ${meetings[0].date}` : name));
    for (const row of meetings) {
      const item = element('article', undefined, 'meeting');
      item.append(element('time', `${row.start}–${row.end} · ${row.room}`), element('strong', row.course_code),
        element('small', row.title), element('small', row.teachers.join(', ')), element('small', row.groups.join(' / ')));
      panel.append(item);
    }
    columns.push(panel);
  }
  $('schedule').replaceChildren(...(columns.length ? columns : [element('p', 'No meetings for this view.', 'hint')]));
  const query = new URLSearchParams(current.id ? { id: current.id } : { token: current.token });
  if (group) query.set('group', group);
  if (teacher) query.set('teacher', teacher);
  $('export').href = `/api/export?${query}`;
}

function renderResult(result) {
  current = result;
  const complete = result.status === 'COMPLETE';
  $('results').hidden = false;
  $('result-title').textContent = result.label ?? (complete ? 'Generated timetable' : 'No feasible timetable found');
  $('result-meta').textContent = `${algorithmLabels[result.algorithm]} · seed ${result.config.seed} · ${result.week_of ? `Week of ${result.week_of}` : 'Weekly template'} · profile revision ${result.profile_revision}${result.id ? ` · timetable revision ${result.revision}` : ''}`;
  const score = result.score;
  $('metrics').replaceChildren(
    metric('Required meetings', `${result.rows.length}/${result.required_meetings}`),
    metric('Hard violations', result.validation.hard_violation_count),
    metric('Soft penalty', score ? number(score.soft) : '—'),
    metric('Initial soft penalty', result.initial_score ? number(result.initial_score.soft) : '—'),
    metric('Objective', score ? number(score.objective) : '—'),
    metric('Validation', result.validation.status.replaceAll('_', ' ')),
  );
  const groups = new Map(), teachers = new Map();
  for (const row of result.rows) {
    row.group_ids.forEach((id, index) => groups.set(id, row.groups[index]));
    row.teacher_ids.forEach((id, index) => teachers.set(id, row.teachers[index]));
  }
  options('filter-group', [['', 'All sections'], ...groups], result.selection.section);
  options('filter-teacher', [['', 'All teachers'], ...teachers]);
  $('filters').hidden = !complete;
  $('export').hidden = !complete;
  $('save-form').hidden = !complete || !result.token;
  renderGrid();
  renderValidation(result);
  renderScores(result);
  renderCurriculum(result);
}

function readConfig(repair) {
  const config = { repair, weights: {} };
  for (const [key, id] of Object.entries({ seed: 'seed', iterations: 'iterations', population_size: 'population', mutation_rate: 'mutation', temperature: 'temperature', cooling_rate: 'cooling' })) {
    if (!$(id).disabled) config[key] = $(id).valueAsNumber;
  }
  for (const input of $('weight-fields').querySelectorAll('input')) config.weights[input.dataset.penalty] = input.valueAsNumber;
  return config;
}

function operation(handler) {
  return async (event) => {
    try { await handler(event); }
    catch (error) { announce(error.message, true); }
  };
}

$('nav-run').onclick = () => screen(false);
$('brand').onclick = (event) => { event.preventDefault(); screen(false); };
$('nav-profiles').onclick = () => screen(true);
$('programme').onchange = () => semesterOptions();
$('semester').onchange = () => sectionOptions($('semester').value);
$('section').onchange = refreshButtons;
$('algorithm').onchange = solverOptions;
$('exception-kind').onchange = exceptionOptions;
$('institution').onchange = () => termOptions();
$('profile-list').onchange = showProfileInfo;
$('revision-list').onchange = refreshButtons;
$('filter-group').onchange = renderGrid;
$('filter-teacher').onchange = renderGrid;

$('run-form').onsubmit = operation(async (event) => {
  event.preventDefault();
  const repair = event.submitter?.value === 'repair';
  if (busy || !model.active) return;
  const profile = model.active.profile.profile_id;
  const body = {
    programme: $('programme').value, semester: Number($('semester').value), section: $('section').value,
    expected_profile_id: profile, algorithm: $('algorithm').value, config: readConfig(repair),
  };
  if ($('week-of').value) body.week_of = $('week-of').value;
  if (repair && $('baseline').value) body.baseline_id = $('baseline').value;
  if (repair && $('exception-kind').value) body.exceptions = [{ kind: $('exception-kind').value, id: $('exception-id').value, period_id: $('exception-period').value }];
  busy = true;
  refreshButtons();
  announce(repair ? 'Repairing the timetable…' : 'Generating a timetable…');
  try {
    const result = await request('/api/generate', body);
    if (profile !== model.active?.profile.profile_id) return;
    renderResult(result);
    announce(result.status === 'COMPLETE' ? 'Timetable ready.' : 'No feasible timetable was found. See the validation details.', result.status !== 'COMPLETE');
    $('results').scrollIntoView({ block: 'start' });
  } finally {
    busy = false;
    refreshButtons();
  }
});

$('load-revision').onclick = operation(async () => {
  const id = $('revision-list').value;
  const result = await request(`/api/timetable?${new URLSearchParams({ id })}`);
  renderResult(result);
  const allowed = [...$('baseline').options].some((option) => option.value === id);
  if (allowed) $('baseline').value = id;
  announce(`Loaded “${result.label}” (revision ${result.revision}).`);
});

$('save-form').onsubmit = operation(async (event) => {
  event.preventDefault();
  const saved = await request('/api/timetable', { token: current?.token, label: $('revision-name').value });
  setState(await request('/api/state'));
  renderResult({ ...current, ...saved, token: undefined });
  renderRevisions(saved.id);
  $('baseline').value = saved.id;
  $('revision-name').value = '';
  announce(`Saved “${saved.label}” as revision ${saved.revision}.`);
});

async function manage(action, profileId, documents) {
  setState(await request('/api/profiles', { action, profile_id: profileId, ...documents }));
}

$('use-profile').onclick = operation(async () => {
  await manage('activate', $('profile-list').value);
  screen(false);
  announce('Active profile changed.');
});
$('default-profile').onclick = operation(async () => {
  await manage('default', $('profile-list').value);
  announce('Default profile updated.');
});
$('delete-profile').onclick = operation(async () => {
  const id = $('profile-list').value;
  if (!window.confirm(`Delete ${id}, its history and saved timetables?`)) return;
  await manage('delete', id);
  announce('Profile deleted.');
});
$('edit-profile').onclick = operation(async () => {
  editing = $('profile-list').value;
  const docs = await request(`/api/profile?${new URLSearchParams({ id: editing })}`);
  for (const key of ['dataset', 'policies', 'curriculum']) $(`edit-${key}`).value = JSON.stringify(docs[key], null, 2);
  $('profile-editor').hidden = false;
  $('audit-note').focus();
});
$('profile-editor').onsubmit = operation(async (event) => {
  event.preventDefault();
  const docs = { note: $('audit-note').value };
  for (const key of ['dataset', 'policies', 'curriculum']) docs[key] = JSON.parse($(`edit-${key}`).value);
  await manage('edit', editing, docs);
  $('profile-editor').hidden = true;
  $('audit-note').value = '';
  announce('Saved a new profile revision with its audit note.');
});
$('recover-form').onsubmit = operation(async (event) => {
  event.preventDefault();
  await manage('recover', $('recover-id').value.trim());
  announce('The profile has a valid active revision.');
});
$('import-form').onsubmit = operation(async (event) => {
  event.preventDefault();
  const docs = {};
  for (const key of ['dataset', 'policies', 'curriculum']) {
    const file = $(`${key}-file`).files[0];
    if (file) docs[key] = JSON.parse(await file.text());
  }
  const id = docs.dataset?.institution?.id, term = docs.dataset?.term?.id;
  if (!id || !term) throw new Error('The dataset must identify its institution and term.');
  await manage('import', `${id}/${term}`, docs);
  profileOptions({ institution_id: id, profile_id: `${id}/${term}` });
  $('import-form').reset();
  announce('Profile imported. Choose Use profile to switch to it.');
});

solverOptions();
refreshButtons();
try { setState(await request('/api/state')); }
catch (error) { screen(true); announce(error.message, true); }
