export const DISCOVERY_SECTIONS = [
  { id: "overseas", label: "해외 인기", title: "해외 인기 영상", description: "미국과 일본의 YouTube 인기 목록을 국가별로 살펴봅니다." },
  { id: "ideas", label: "최근 소재", title: "최근 공개된 인기 영상", description: "선택한 국가의 인기 목록 중 기준 시각 이전 72시간 내 공개된 영상입니다." },
  { id: "small", label: "소규모 채널", title: "소규모 채널의 인기 영상", description: "공개 구독자 수가 5만 이하로 확인된 채널의 인기 영상입니다." },
  { id: "categories", label: "카테고리", title: "카테고리·영상 길이", description: "국가·분야별 YouTube 인기 목록을 영상 길이로 필터링합니다." },
] as const;
export type DiscoverySection = typeof DISCOVERY_SECTIONS[number]["id"];
export function discoverySection(value: unknown): DiscoverySection {
  return DISCOVERY_SECTIONS.find(item => item.id === value)?.id ?? "overseas";
}
export function discoveryHref(value: DiscoverySection): string {
  return "/opportunities?section=" + discoverySection(value);
}
export const RADAR_HOME_TABS = [
  { id: "home", label: "홈" },
  { id: "early", label: "급상승" },
  { id: "keywords", label: "키워드" },
  { id: "series", label: "시계열" },
  { id: "share", label: "점유율·리포트" },
] as const;
export function radarHomeTab(value: unknown): typeof RADAR_HOME_TABS[number]["id"] {
  return RADAR_HOME_TABS.find(item => item.id === value)?.id ?? "home";
}
