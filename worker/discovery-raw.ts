import {projectDiscoveryVideo,withPublicSubscribers,RAW_CATEGORY_OPTIONS,type RawDiscoveryResponse,type RawDiscoveryVideo,type RawRegion} from "../lib/discovery-raw.ts";
type Context={waitUntil(promise:Promise<unknown>):void};
type KeyEnv={YT_API_KEY?:string};
const regions=new Set(["KR","US","JP"]),categories=new Set<string>(RAW_CATEGORY_OPTIONS.map(r=>r[0]));
// Fixed chart/region/category buckets, no user-supplied IDs or D1 access.
const TTL=3600;
const reply=(body:unknown,status=200,cacheable=false,ttl=TTL)=>new Response(JSON.stringify(body),{status,headers:{"Content-Type":"application/json; charset=utf-8","Cache-Control":cacheable?"public, max-age="+Math.min(ttl,300)+", s-maxage="+ttl:"no-store",...(status===405?{Allow:"GET"}:{})}});
function cacheKey(origin:string,region:string,category:string|null,small=false){
 const u=new URL("/api/youtube/discovery",origin);const p=new URLSearchParams({region});if(category)p.set("category",category);if(small)p.set("small","1");u.search=p.toString();return new Request(u.toString());
}
async function upstream(endpoint:"videos"|"channels",params:Record<string,string>,key:string){
 const u=new URL("https://www.googleapis.com/youtube/v3/"+endpoint);u.search=new URLSearchParams({...params,key}).toString();
 const r=await fetch(u,{headers:{Accept:"application/json"}});if(!r.ok)throw new Error("youtube_unavailable");
 const data=await r.json() as {items?:unknown[]};if(!Array.isArray(data.items))throw new Error("invalid_response");return data.items;
}
export async function handleRawDiscovery(request:Request,env:KeyEnv,ctx:Context):Promise<Response>{
 if(request.method!=="GET")return reply({code:"method_not_allowed"},405);
 const url=new URL(request.url),region=url.searchParams.get("region")??"KR",category=url.searchParams.get("category"),smallParam=url.searchParams.get("small"),small=smallParam==="1";
 if(!regions.has(region)||category!==null&&!categories.has(category)||smallParam!==null&&smallParam!=="1"||small&&category!==null)return reply({code:"invalid_filter"},400);
 if(!env.YT_API_KEY)return reply({code:"youtube_not_configured",error:"YouTube API 연결을 확인해 주세요."},503);
 const cache=(typeof caches!=="undefined"?(caches as CacheStorage & {default?:Cache}).default:undefined);
 const key=cacheKey(url.origin,region,category,small);
 const hit=await cache?.match(key).catch(()=>undefined);if(hit)return hit;
 try{
  const baseKey=cacheKey(url.origin,region,category);const baseHit=small?await cache?.match(baseKey).catch(()=>undefined):undefined;
  let data:RawDiscoveryResponse;
  if(baseHit){data=await baseHit.json() as RawDiscoveryResponse;}
  else{
   const params:Record<string,string>={part:"snippet,statistics,contentDetails",chart:"mostPopular",regionCode:region,maxResults:"25"};
   if(category)params.videoCategoryId=category;
   const result=await upstream("videos",params,env.YT_API_KEY);
   const videos=result.slice(0,25).flatMap(item=>{if(!item||typeof item!=="object")return [];const v=projectDiscoveryVideo(item as Parameters<typeof projectDiscoveryVideo>[0]);return v?[v]:[]});
   data={source:"youtube_data_api",region:region as RawRegion,categoryId:category,capturedAt:new Date().toISOString(),subscriberCapturedAt:null,subscriberStatus:"not_requested",videos};
   if(cache)ctx.waitUntil(cache.put(baseKey,reply(data,200,true)).catch(()=>{}));
  }
  if(small){
   const ids=[...new Set(data.videos.flatMap((v:RawDiscoveryVideo)=>v.channelId?[v.channelId]:[]))].slice(0,25);
   const channels=ids.length?await upstream("channels",{part:"statistics",id:ids.join(",")},env.YT_API_KEY):[];
   data={...data,videos:withPublicSubscribers(data.videos,channels as Parameters<typeof withPublicSubscribers>[1]),subscriberCapturedAt:new Date().toISOString(),subscriberStatus:"ready"};
  }
  const remaining=Math.max(1,Math.min(TTL,TTL-Math.ceil((Date.now()-Date.parse(data.capturedAt))/1000)));
  const response=reply(data,200,true,remaining);
  if(small&&cache)ctx.waitUntil(cache.put(key,response.clone()).catch(()=>{}));
  return response;
 }catch{
  return reply({code:"youtube_unavailable",error:"YouTube 원본 데이터를 불러오지 못했습니다. 잠시 후 다시 확인해 주세요."},502);
 }
}
