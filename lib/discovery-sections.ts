export const DISCOVERY_SECTIONS = [
  { id: "overseas", label: "해외 선행", title: "해외 선행 관측", description: "해외와 국내 인기 표본에 같은 영상이 등장한 시점을 비교합니다." },
  { id: "ideas", label: "상승 소재", title: "상승하는 영상 소재", description: "세 번 이상 관측하고 조회 증가와 가속을 확인한 영상입니다." },
  { id: "small", label: "소규모 채널", title: "소규모 채널의 상승", description: "공개 구독자 5만 이하로 확인된 상승 영상입니다." },
  { id: "categories", label: "카테고리", title: "카테고리·영상 길이", description: "같은 범위의 두 수집 구간에 등장한 영상 수를 비교합니다." },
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
