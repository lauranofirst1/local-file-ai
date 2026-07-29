export interface RenameRecommendation {
  id: string;
  currentName: string;
  recommendedName: string;
  confidence: string;
  category: string;
  fileType: 'PDF' | 'TXT' | 'MD';
}

export interface StructureRecommendation {
  id: string;
  fileName: string;
  currentFolder: string;
  targetFolder: string;
  confidence: string;
}

// 💡 백엔드가 넘겨주는 전체 파일 1개의 타입 정의
export interface CurrentFileItem {
  id: string;
  name: string;
  ext: string;
  path: string;
}

// 💡 리턴 타입에 currentFiles 배열 추가
export interface StructureResult {
  recommendations: StructureRecommendation[];
  currentFiles: CurrentFileItem[]; 
  totalFilesCount: number;
}

export interface ReanalyzeResponse {
  message: string;
  rename_count: number;
  move_count: number;
}

export interface IndexPathResponse {
  count: number;
  indexed: number;
  analyzed: number;
}

const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';

/**
 * 0. 선택한 로컬 파일/폴더 인덱싱 (POST /files/index)
 */
export const indexSelectedPath = async (path: string): Promise<IndexPathResponse | null> => {
  try {
    const response = await fetch(`${BASE_URL}/files/index`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, analyze: false }),
    });
    if (!response.ok) throw new Error('파일 인덱싱 요청 실패');
    return await response.json();
  } catch (error) {
    console.error('Index API 에러:', error);
    return null;
  }
};

/**
 * 1. 파일명 변경 추천 목록 조회 (GET /files/rename)
 */
export const getRenameRecommendations = async (): Promise<RenameRecommendation[]> => {
  try {
    const response = await fetch(`${BASE_URL}/files/rename`);
    if (!response.ok) throw new Error('파일명 추천 조회 실패');
    
    const data = await response.json();
    const items = data.items || (Array.isArray(data) ? data : []);

    return items.map((item: any, index: number) => {
      let confidenceStr = '0%';
      if (typeof item.confidence === 'number') {
        const val = item.confidence > 1 ? item.confidence : item.confidence * 100;
        confidenceStr = `${Math.round(val)}%`;
      } else if (item.confidence) {
        confidenceStr = String(item.confidence);
      }

      return {
        id: String(item.id || index + 1),
        currentName: item.old || item.currentName || '이름 없음',
        recommendedName: item.next || item.recommendedName || '추천 이름 없음',
        confidence: confidenceStr,
        category: item.category || '일반 문서',
        fileType: (item.ext === 'Markdown' ? 'MD' : item.ext || item.fileType || 'PDF') as 'PDF' | 'TXT' | 'MD',
      };
    });
  } catch (error) {
    console.error('Rename API 에러:', error);
    return [];
  }
};

/**
 * 2. 파일명 변경 적용 (POST /files/rename/apply)
 */
export const applyRenameRecommendations = async (
  selectedIds: string[],
  recommendations: RenameRecommendation[] = []
) => {
  try {
    const selectedIdSet = new Set(selectedIds.map(String));
    const response = await fetch(`${BASE_URL}/files/rename/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ids: selectedIds,
        items: recommendations
          .filter((item) => selectedIdSet.has(String(item.id)))
          .map((item) => ({ id: String(item.id), name: item.recommendedName })),
      }),
    });
    return await response.json();
  } catch (error) {
    console.error('Apply Rename API 에러:', error);
  }
};

/**
 * 3. 파일 이동 추천 목록, 전체 파일 배열, 전체 개수 조회 (GET /files/move)
 */
export const getStructureRecommendations = async (): Promise<StructureResult> => {
  try {
    const response = await fetch(`${BASE_URL}/files/move`);
    if (!response.ok) throw new Error('폴더 구조 추천 조회 실패');
    
    const data = await response.json();
    const items = data.recommendations || data.items || (Array.isArray(data) ? data : []);

    //  1. 백엔드 current_files 매핑
    const rawFiles = data.current_files || [];
    const mappedCurrentFiles: CurrentFileItem[] = rawFiles.map((file: any, index: number) => ({
      id: String(file.id || index + 1),
      name: file.name || '파일명 없음',
      ext: file.ext || 'PDF',
      path: file.path || 'Documents',
    }));

    // 💡 2. 이동 추천 항목 매핑
    const mappedRecommendations = items.map((item: any, index: number) => {
      let confidenceStr = '0%';
      if (typeof item.confidence === 'number') {
        const val = item.confidence > 1 ? item.confidence : item.confidence * 100;
        confidenceStr = `${Math.round(val)}%`;
      } else if (item.confidence) {
        confidenceStr = String(item.confidence);
      }

      return {
        id: String(item.id || index + 1),
        fileName: item.fileName || item.old || item.name || '파일명 없음',
        currentFolder: item.from_ || item.currentFolder || item.current_path || item.path || '현재 폴더',
        targetFolder: item.to || item.targetFolder || item.target_path || item.next || '추천 폴더',
        confidence: confidenceStr,
      };
    });

    // 💡 3. recommendations, currentFiles, totalFilesCount 세 가지를 모두 전달
    return {
      recommendations: mappedRecommendations,
      currentFiles: mappedCurrentFiles, 
      totalFilesCount: mappedCurrentFiles.length || items.length,
    };
  } catch (error) {
    console.error('Move API 에러:', error);
    return { recommendations: [], currentFiles: [], totalFilesCount: 0 };
  }
};

/**
 * 4. 파일 이동 적용 (POST /files/move/apply)
 */
export const applyStructureRecommendations = async (
  selectedIds: string[],
  recommendations: StructureRecommendation[] = []
) => {
  try {
    const selectedIdSet = new Set(selectedIds.map(String));
    const response = await fetch(`${BASE_URL}/files/move/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ids: selectedIds,
        items: recommendations
          .filter((item) => selectedIdSet.has(String(item.id)))
          .map((item) => ({ id: String(item.id), target_folder: item.targetFolder })),
      }),
    });
    return await response.json();
  } catch (error) {
    console.error('Apply Move API 에러:', error);
  }
};

/**
 * 5. 재분석 (POST /files/reanalyze)
 */
export const reanalyzeProject = async (): Promise<ReanalyzeResponse | null> => {
  try {
    const response = await fetch(`${BASE_URL}/files/reanalyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    if (!response.ok) throw new Error('재분석 요청 실패');
    return await response.json();
  } catch (error) {
    console.error('Reanalyze API 에러:', error);
    return null;
  }
};
