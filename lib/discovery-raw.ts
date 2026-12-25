import type { DiscoverySection } from './discovery-sections';
export type RawRegion = 'KR'|'US'|'JP';
export type DurationFilter = 'all'|'under-3m'|'over-3m'|'unknown';
export type RawDiscoveryVideo={id:string;title:string;channel:string|null;channelId:string|null;categoryId:string|null;publishedAt:string|null;thumbnail:string|null;views:number|null;likes:number|null;durationSeconds:number|null;subscriberCount:number|null};
export type RawDiscoveryResponse={source:'youtube_data_api';region:RawRegion;categoryId:string|null;capturedAt:string;subscriberCapturedAt:string|null;subscriberStatus:'not_requested'|'ready';videos:RawDiscoveryVideo[]};
type RawItem={id?:string;snippet?:{title?:string;channelTitle?:string;channelId?:string;categoryId?:string;publishedAt?:string;thumbnails?:Record<string,{url?:string}>};statistics?:{viewCount?:string;likeCount?:string};contentDetails?:{duration?:string}};
type ChannelItem={id?:string;statistics?:{subscriberCount?:string;hiddenSubscriberCount?:boolean}};
const safeCount=(s:unknown):number|null=>typeof s==='string'&&/^\d+$/.test(s)&&Number.isSafeInteger(Number(s))?Number(s):null;
const validId=(id:unknown):id is string=>typeof id==='string'&&/^[A-Za-z0-9_-]{11}$/.test(id);
const validChannel=(id:unknown):id is string=>typeof id==='string'&&/^UC[A-Za-z0-9_-]{22}$/.test(id);
const nonempty=(s:unknown):string|null=>typeof s==='string'&&s.trim()?s:null;
function duration(s:unknown):number|null{
 if(typeof s!=='string')return null; const m=s.match(/^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$/); if(!m||!m.slice(1).some(v=>v!==undefined))return null;
 const n=Number(m[1]??0)*86400+Number(m[2]??0)*3600+Number(m[3]??0)*60+Number(m[4]??0);return Number.isFinite(n)&&n>0?n:null;
}
export function projectDiscoveryVideo(item:RawItem):RawDiscoveryVideo|null{
 if(!validId(item.id)||!nonempty(item.snippet?.title))return null;const s=item.snippet!;
 const thumb=s.thumbnails?.high?.url??s.thumbnails?.medium?.url??s.thumbnails?.default?.url;
 const thumbnail=typeof thumb==='string'&&/^https:\/\/(?:[a-z0-9-]+\.)?ytimg\.com\//i.test(thumb)?thumb:null;
 return {id:item.id,title:s.title!,channel:nonempty(s.channelTitle),channelId:validChannel(s.channelId)?s.channelId:null,categoryId:nonempty(s.categoryId),publishedAt:typeof s.publishedAt==='string'&&Number.isFinite(Date.parse(s.publishedAt))?s.publishedAt:null,thumbnail,
 views:safeCount(item.statistics?.viewCount),likes:safeCount(item.statistics?.likeCount),durationSeconds:duration(item.contentDetails?.duration),subscriberCount:null};
}
export function withPublicSubscribers(videos:RawDiscoveryVideo[],channels:ChannelItem[]):RawDiscoveryVideo[]{
 const counts=new Map<string,number>(); for(const c of channels){if(!validChannel(c.id)||c.statistics?.hiddenSubscriberCount!==false)continue;const n=safeCount(c.statistics.subscriberCount);if(n!==null)counts.set(c.id,n)}
 return videos.map(v=>({...v,subscriberCount:v.channelId?counts.get(v.channelId)??null:null}));
}
export function filterDiscoveryVideos(videos:RawDiscoveryVideo[],section:DiscoverySection,filter:DurationFilter,now:number):RawDiscoveryVideo[]{
 return videos.filter(v=>{
  if(section==='ideas'){const published=v.publishedAt?Date.parse(v.publishedAt):NaN;if(!Number.isFinite(published)||published>now||published<now-72*3600*1000)return false;}
  if(section==='small'&&(v.subscriberCount===null||v.subscriberCount>50000))return false;
  if(section==='categories'&&filter!=='all')return filter==='unknown'?v.durationSeconds===null:filter==='under-3m'?v.durationSeconds!==null&&v.durationSeconds<=180:v.durationSeconds!==null&&v.durationSeconds>180;
  return true;
 });
}
export const RAW_CATEGORY_OPTIONS=[['10','음악'],['20','게임'],['24','엔터테인먼트'],['25','뉴스·정치'],['17','스포츠'],['1','영화·애니메이션'],['28','과학기술'],['23','코미디']] as const;
