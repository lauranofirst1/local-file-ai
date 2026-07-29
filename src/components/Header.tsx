interface HeaderProps {
  currentMenu: 'search' | 'organize' | 'files';
  selectedPath: string;
  onSelectFolder: () => void;
}

const menuCopy = {
  search: {
    title: '파일 찾기',
    description: '파일명 대신 내용과 날짜로 찾아보세요.',
  },
  organize: {
    title: '폴더 정리',
    description: '현재 구조와 변경 후 구조를 비교하세요.',
  },
  files: {
    title: '전체 파일',
    description: '현재 폴더에서 분석된 문서를 확인하세요.',
  },
}

export default function Header({ currentMenu, selectedPath, onSelectFolder }: HeaderProps) {
  const currentCopy = menuCopy[currentMenu]

  return (
    <div className="h-16 bg-white border-b border-gray-200/80 px-8 flex items-center justify-between shrink-0">
      <div>
        <h2 className="text-base font-bold text-gray-900">
          {currentCopy.title}
        </h2>
        <p className="text-xs text-gray-400 truncate max-w-xl">
          {selectedPath || currentCopy.description}
        </p>
      </div>

      <div className="flex items-center gap-3">
        <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-600 border border-emerald-200/60">
          <div className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></div>
          <span>Local Ai</span>
        </div>

        <button
          onClick={onSelectFolder}
          className="flex items-center gap-2 px-3.5 py-1.5 border border-gray-200 hover:bg-gray-50 rounded-xl text-xs font-medium text-gray-700 transition shadow-2xs cursor-pointer"
        >
          <img className="w-4 h-4" src="/component-15.svg" alt="폴더 선택" />
          <span>폴더 선택</span>
        </button>
      </div>
    </div>
  );
}
