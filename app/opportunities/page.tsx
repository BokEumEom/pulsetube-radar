import type { Metadata } from "next";
import { OpportunityBoard } from "./opportunity-board";
import { discoverySection } from "@/lib/discovery-sections";
export const metadata: Metadata = {
  title:"콘텐츠 기회 탐색 | PulseTube Radar",
  description:"국가별 인기 영상, 최근 공개 소재, 소규모 채널 및 카테고리를 원본 데이터로 탐색",
  robots:{index:false,follow:false},
};
export default async function OpportunityPage({searchParams}:{searchParams:Promise<{section?:string}>}){
  const params=await searchParams;
  return <OpportunityBoard initialSection={discoverySection(params.section)}/>;
}
