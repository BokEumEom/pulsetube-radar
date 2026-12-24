import type { Metadata } from "next";
import { OpportunityBoard } from "./opportunity-board";
import { discoverySection } from "@/lib/discovery-sections";
export const metadata: Metadata = {
  title:"콘텐츠 기회 탐색 | PulseTube Radar",
  description:"소재 후보, 소규모 채널, 해외 선행 관측 및 카테고리 흐름을 함께 살펴보는 실험 페이지",
  robots:{index:false,follow:false},
};
export default async function OpportunityPage({searchParams}:{searchParams:Promise<{demo?:string;section?:string}>}){
  const params=await searchParams;
  return <OpportunityBoard initialDemo={params.demo==="1"} initialSection={discoverySection(params.section)}/>;
}
