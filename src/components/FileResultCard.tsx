import { useState } from 'react';
import { SearchResult } from '../api/searchApi';
import { getPreprocessPreview, PreviewItem } from '../api/preprocessApi';

interface Props {
  item: SearchResult;
}

export default function FileResultCard({ item }: Props) {
  const [isPreviewOpen, setIsPreviewOpen] = useState(false);
  const [previewResult, setPreviewResult] = useState<PreviewItem | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const handleOpenPreview = async () => {
    setIsPreviewOpen(true);

    if (!previewResult) {
      setIsLoading(true);

      // 백엔드로 보낼 동적 경로 정제
      // 백엔드 path가 이미 존재하면 쓰되, 파일명과 확장자가 잘 붙어있도록 유연하게 파싱
      let targetPath = item.path || '';
      
      // 경로가 비어있으면 title(파일명) 활용
      if (!targetPath) {
        targetPath = item.title;
      }

      // 확장자가 안 붙어있으면 item.type으로 보정
      const hasExtension = /\.[a-zA-Z0-9]+$/.test(targetPath);
      if (!hasExtension && item.type) {
        targetPath = `${targetPath}.${item.type.toLowerCase()}`;
      }

      console.log('📌 백엔드로 전송하는 파일 경로:', targetPath);

      const res = await getPreprocessPreview(targetPath);

      if (res) {
        const firstItem = Array.isArray(res.items) ? res.items[0] : null;
        const extractedText =
          firstItem?.preview_text ||
          firstItem?.normalized_text ||
          firstItem?.raw_text ||
          res.first_page_text ||
          res.text ||
          res.content ||
          JSON.stringify(res, null, 2);

        setPreviewResult({
          path: firstItem?.path || targetPath,
          name: firstItem?.name || item.title,
          extension: firstItem?.extension || item.type,
          preview_text: extractedText,
        });
      } else {
        setPreviewResult({
          path: targetPath,
          name: item.title,
          extension: item.type,
          preview_text: `파일을 찾을 수 없거나 텍스트를 추출할 수 없습니다.\n(전송 경로: ${targetPath})`,
        });
      }
      setIsLoading(false);
    }
  };

  return (
    <>
      <div className="component-6 py-4 hover:bg-gray-50/60 rounded-xl px-2 transition flex items-start justify-between gap-4">
        <div className="flex items-start gap-3.5">
          {/* 확장자 배지 */}
          <div
            className={`w-9 h-9 rounded-xl flex items-center justify-center font-bold text-[10px] shrink-0 ${
              item.type === 'PDF'
                ? 'bg-red-50 text-red-500 border border-red-100'
                : item.type === 'TXT'
                ? 'bg-blue-50 text-blue-500 border border-blue-100'
                : 'bg-emerald-50 text-emerald-600 border border-emerald-100'
            }`}
          >
            <div>{item.type}</div>
          </div>

          {/* 메타데이터 */}
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span
                onClick={handleOpenPreview}
                className="font-bold text-xs text-gray-800 hover:text-indigo-600 cursor-pointer transition"
              >
                {item.title}
              </span>
              <span className="px-1.5 py-0.5 text-[10px] font-bold text-indigo-600 bg-indigo-50 rounded-md border border-indigo-100">
                {item.matchScore}
              </span>
            </div>

            <div className="text-[10px] text-gray-400 font-medium">
              {item.path} · {item.date}
            </div>

            <div className="text-[11px] text-gray-600 pt-0.5 leading-relaxed">
              <span dangerouslySetInnerHTML={{ __html: item.snippetHighlight }} />
            </div>
          </div>
        </div>

        {/* 열기 버튼 */}
        <div className="flex items-center gap-1.5 shrink-0 pt-1">
          <button
            onClick={handleOpenPreview}
            title="문서 미리보기 추출"
            className="p-2 text-gray-400 hover:text-indigo-600 hover:bg-white rounded-lg border border-transparent hover:border-gray-200 transition shadow-2xs cursor-pointer"
          >
            <img className="w-4 h-4" src="/component-17.svg" alt="열기" />
          </button>
        </div>
      </div>

      {/* 미리보기 모달 */}
      {isPreviewOpen && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-xs flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl max-w-xl w-full p-6 space-y-4 shadow-xl border border-gray-100">
            <div className="flex items-center justify-between pb-3 border-b border-gray-100">
              <div>
                <h3 className="font-bold text-sm text-gray-900">{item.title}</h3>
                <p className="text-[11px] text-gray-400">문서 원문 미리보기</p>
              </div>
              <button
                onClick={() => setIsPreviewOpen(false)}
                className="text-gray-400 hover:text-gray-600 font-bold text-sm px-2 cursor-pointer"
              >
                ✕
              </button>
            </div>

            <div className="max-h-80 overflow-y-auto bg-gray-50 p-4 rounded-xl text-xs text-gray-700 leading-relaxed font-mono whitespace-pre-wrap border border-gray-200/60">
              {isLoading ? (
                <div className="py-8 text-center text-gray-400">
                  문서 텍스트를 추출하는 중입니다...
                </div>
              ) : (
                previewResult?.preview_text || '추출된 미리보기 텍스트가 없습니다.'
              )}
            </div>

            <div className="flex items-center justify-between pt-2">
              <span className="text-[10px] text-gray-400">
                경로: {previewResult?.path || item.path}
              </span>
              <button
                onClick={() => setIsPreviewOpen(false)}
                className="px-4 py-2 bg-gray-100 hover:bg-gray-200 text-gray-700 font-semibold text-xs rounded-xl transition cursor-pointer"
              >
                닫기
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
