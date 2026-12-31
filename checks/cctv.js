// OK影视 5.1.6 / QuickJS. Only official CCTV programme metadata is requested.
const channels = [
  ['纪录片', 'CHAL1460955924871139'],
  ['电视剧', 'CHAL1460955853485115'],
  ['动画片', 'CHAL1460955899450127']
];
const classes = channels.map(([name]) => ({type_id: name, type_name: name}));
const albums = new Map();
const out = JSON.stringify;
const base = 'https://api.cntv.cn/';
const headers = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://tv.cctv.com/'};
const blocked = /音乐|演唱会|歌曲|歌舞|交响乐|演奏会|音樂|歌唱|音乐会|[ＭM][ＶV]/i;
const albumId = /^VIDA[a-zA-Z0-9]{12,64}$/;
const videoId = /^[0-9a-f]{32}$/i;

function read(url) {
  try {
    const response = http(url, {async: false, headers, timeout: 9000});
    if (Number(response.code) === 200) return JSON.parse(response.content) || {};
  } catch (_) {}
  return {};
}

function catalogue(name, page) {
  const item = channels.find(pair => pair[0] === name);
  const pg = Math.max(1, parseInt(page, 10) || 1);
  const result = {page: pg, limit: 24, total: 0, pagecount: 1, list: []};
  if (!item) return result;
  const fc = encodeURIComponent(name);
  const fields = name === '纪录片' ? 'fc=' + fc + '&channel=&sc=&year=&letter=' :
    'area=&sc=&fc=' + fc + (name === '电视剧' ? '&year=' : '') + '&letter=';
  const data = read(base + 'list/getVideoAlbumList?channelid=' + item[1] + '&' + fields +
    '&p=' + pg + '&n=24&serviceId=tvcctv&topv=1&t=json').data;
  if (!data || !Array.isArray(data.list)) return result;
  result.total = Number(data.total) || data.list.length;
  result.pagecount = Math.max(1, Math.ceil(result.total / 24));
  for (const a of data.list) {
    if (!a || !albumId.test(a.id) || !a.title || blocked.test(a.title + ' ' + a.sc)) continue;
    const card = {
      vod_id: a.id, vod_name: a.title, type_name: name,
      vod_pic: a.image || a.image2 || '', vod_remarks: a.sc || name,
      vod_content: a.brief || '', vod_year: a.year || ''
    };
    albums.set(a.id, card);
    if (albums.size > 180) albums.delete(albums.keys().next().value);
    result.list.push(card);
  }
  return result;
}

function detail(id) {
  if (!albumId.test(id)) return out({list: []});
  const episodes = [], seen = new Set();
  let first;
  for (let page = 1; page <= 5; page++) {
    const data = read(base + 'NewVideo/getVideoListByAlbumIdNew?id=' + id +
      '&serviceId=tvcctv&p=' + page + '&n=100&mode=0&pub=1').data;
    if (!data || !Array.isArray(data.list)) break;
    for (const ep of data.list) {
      if (!ep || !videoId.test(ep.guid) || seen.has(ep.guid) || Number(ep.vip_flag)
          || blocked.test(ep.title + ' ' + ep.sc)) continue;
      seen.add(ep.guid);
      if (!first) first = ep;
      const label = String(ep.title || ('第' + (episodes.length + 1) + '集')).replace(/[#＃$\r\n]/g, ' ');
      episodes.push(label + '$' + ep.guid);
    }
    if (data.list.length < 100 || page * 100 >= Number(data.total)) break;
  }
  if (!first) return out({list: [], msg: '央视网暂无公开分集'});
  const card = albums.get(id) || {vod_id: id, vod_name: first.title, vod_pic: first.image || ''};
  return out({list: [Object.assign({}, card, {
    vod_play_from: '央视网', vod_play_url: episodes.join('#'), vod_remarks: episodes.length + ' 集'
  })]});
}

function play(flag, id) {
  const url = videoId.test(id) && read('https://vdn.apps.cntv.cn/api/getHttpVideoInfo.do?pid=' + id).hls_url;
  if (typeof url !== 'string' || !/^https?:\/\/[^\s]+\.m3u8(?:\?[^\s]*)?$/i.test(url))
    return out({parse: 0, url: '', msg: '央视网未提供可用播放地址'});
  return out({parse: 0, jx: 0, url, header: headers});
}

let recommendations = [], refreshed = 0;
function featured() {
  if (recommendations.length && Date.now() - refreshed < 60000) return recommendations;
  const list = catalogue('纪录片', 1).list;
  list.sort((a, b) => Number(b.vod_name.includes('能源革命')) - Number(a.vod_name.includes('能源革命')));
  recommendations = list;
  refreshed = Date.now();
  return list;
}

export default {
  init() {},
  home() { return out({class: classes, list: featured()}); },
  homeVod() { return out({list: featured()}); },
  category(name, page) { return out(catalogue(name, page)); },
  detail, play,
  search() { return out({list: []}); },
  sniffer() { return false; },
  isVideo(url) { return /\.m3u8(?:\?|$)/i.test(url); },
  destroy() { albums.clear(); recommendations = []; }
};
