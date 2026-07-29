export interface SearchResult {
  id: string;
  title: string;
  type: 'PDF' | 'TXT' | 'MD';
  matchScore: string;
  path: string;
  date: string;
  snippetPre: string;
  snippetHighlight: string;
  snippetPost: string;
}

// 💡 백엔드 스키마 기반 2주차 추가 타입 정의
export interface RenameRecommendation {
  id: number;
  old: string;
  next: string;
  path: string;
  ext: string;
  confidence: number;
}

export interface MoveRecommendation {
  id: string;
  name: string;
  from_: string;
  to: string;
  confidence: number;
}

export interface ApplyResponse {
  applied: number;
  status: string;
}

const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';

/**
 * 1. [GET /files/search] 동적 검색 API 호출
 */
export const fetchSearchResults = async (
  q: string = '',
  types: string = '',
  date: string = 'all',
  sort: string = 'score'
): Promise<SearchResult[]> => {
  try {
    const params = new URLSearchParams({ q, types, date, sort });
    const response = await fetch(`${BASE_URL}/files/search?${params.toString()}`);

    if (!response.ok) {
      throw new Error(`검색 API 요청 실패 (${response.status})`);
    }

    const data = await response.json();
    const items = data.items || [];

    return items.map((item: any, index: number) => {
      const extUpper = (item.ext || 'PDF').toUpperCase();
      const fileType = (extUpper === 'MARKDOWN' ? 'MD' : extUpper) as 'PDF' | 'TXT' | 'MD';

      const rawPath = item.path || '';
      const rawName = item.name || '제목 없음';

      return {
        id: String(index + 1),
        title: rawName,
        type: fileType,
        matchScore: item.score ? `${item.score}%` : '0%',
        path: rawPath,
        date: item.modified || '',
        snippetPre: '',
        snippetHighlight: item.snippet || '',
        snippetPost: '',
      };
    });
  } catch (error) {
    console.error('Search API 에러:', error);
    return [];
  }
};

// =========================================================
// 💡 [2주차 추가] 백엔드 AI 추천 및 최종 적용 API 함수들
// =========================================================

/**
 * 2. [GET /files/rename] AI 파일명 변경 추천 목록 수신
 */
export const fetchRenameRecommendations = async (): Promise<RenameRecommendation[]> => {
  try {
    const response = await fetch(`${BASE_URL}/files/rename`);
    if (!response.ok) {
      throw new Error(`Rename API 요청 실패 (${response.status})`);
    }
    const data = await response.json();
    return data.items || [];
  } catch (error) {
    console.error('Rename API 에러:', error);
    return [];
  }
};

/**
 * 3. [GET /files/move] AI 폴더 이동 추천 목록 수신
 */
export const fetchMoveRecommendations = async (): Promise<MoveRecommendation[]> => {
  try {
    const response = await fetch(`${BASE_URL}/files/move`);
    if (!response.ok) {
      throw new Error(`Move API 요청 실패 (${response.status})`);
    }
    const data = await response.json();
    return data.recommendations || [];
  } catch (error) {
    console.error('Move API 에러:', error);
    return [];
  }
};

/**
 * 4. [POST /files/rename/apply] 선택한 파일명 추천 적용 요청
 */
export const applyRecommendations = async (selectedIds: string[]): Promise<ApplyResponse | null> => {
  try {
    const response = await fetch(`${BASE_URL}/files/rename/apply`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ ids: selectedIds }),
    });

    if (!response.ok) {
      throw new Error(`Apply API 요청 실패 (${response.status})`);
    }

    return await response.json();
  } catch (error) {
    console.error('Apply API 에러:', error);
    return null;
  }
};
