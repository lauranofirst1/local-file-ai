const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';

export interface PreprocessPreviewResponse {
  first_page_text?: string;
  text?: string;
  content?: string;
  items?: PreviewItem[];
  detail?: any;
  [key: string]: any;
}

export interface PreviewItem {
  path: string;
  name: string;
  extension: string;
  raw_text?: string;
  normalized_text?: string;
  preview_text: string;
}

/**
 * [POST /preprocess/extract-first-page] PDF/문서 첫 페이지 텍스트 추출 API
 */
export const getPreprocessPreview = async (
  path: string
): Promise<PreprocessPreviewResponse | null> => {
  try {
    const response = await fetch(`${BASE_URL}/preprocess/extract-first-page`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      // 백엔드가 path 키값을 기대하는 형태
      body: JSON.stringify({ path }),
    });

    if (!response.ok) {
      // 400 등의 에러 원인을 백엔드 응답 디테일로 확인
      const errorDetail = await response.text();
      console.error(`백엔드 400 상세 에러 내용:`, errorDetail);
      throw new Error(`전처리 API 요청 실패 (${response.status})`);
    }

    const data: PreprocessPreviewResponse = await response.json();
    return data;
  } catch (error) {
    console.error('Preprocess Preview API 에러:', error);
    return null;
  }
};
