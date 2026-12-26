// Quick Match: the races on offer, in the game's own kind of XML. The same as
// server/events.py, which explains it. Change RACES to offer others.
export const QUICK_MATCH = 8;
const FIRST_EVENT = 800001;
const LANGUAGES = 'JP US GB FR IT DE ES PT RU PL EL KR CZ HU TW BP MS NL TR'.split(' ');

// Each: course label, laps, title.
export const RACES = [
  ['highspeedring', 2, 'High Speed Ring'],
  ['mini', 3, 'Autumn Ring Mini'],
  ['tsukuba', 3, 'Tsukuba Circuit'],
  ['deepforest', 2, 'Deep Forest Raceway'],
  ['daytona', 3, 'Daytona International Speedway'],
];

const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const texts = (tag, words) => `<${tag}>${LANGUAGES.map(c => `<${c}>${esc(words)}</${c}>`).join('')}</${tag}>`;
const values = (tag, kw) => `<${tag}>${Object.entries(kw).map(([k, v]) => `<${k} value="${v}"/>`).join('')}</${tag}>`;

export function folderList() {
  return `<event_list><event><id>${QUICK_MATCH}</id>${texts('title', 'Quick Match')}` +
    texts('one_line_title', 'Quick Match') + texts('description', 'Races with whoever is on this server.') +
    '<begin_date>2013-12-06T00:00:00Z</begin_date><end_date>2099-12-31T00:00:00Z</end_date>' +
    `<event_type>0</event_type><event_id_list>${RACES.map((_, i) => FIRST_EVENT + i).join()}</event_id_list></event></event_list>`;
}

export function folder(number) {
  if (number !== QUICK_MATCH) return null;
  const races = RACES.map(([course, laps, title], i) =>
    `<event><event_id value="${FIRST_EVENT + i}"/><game_mode value="ONLINE_BATTLE"/>` +
    `<information>${texts('title', title)}${texts('one_line_title', title)}` +
    `${texts('description', `${laps} laps with whoever is on this server.`)}</information>` +
    values('regulation', { kart_permitted: -1 }) + `<track><course_code label="${course}"/></track>` +
    values('race', { complete_type: 'BYLAPS', race_limit_laps: laps, start_type: 'GRID', entry_max: 16, racers_max: 16 }) +
    '</event>');
  return '<?xml version="1.0" encoding="UTF-8"?>\n<xml><GameParameter version="112">' +
    `<folder_id value="${QUICK_MATCH}"/><events>${races.join('')}</events>` +
    values('online_room', { room_type: 'QUICK_MATCH', room_max: 16, racer_max: 16 }) + '</GameParameter></xml>';
}
