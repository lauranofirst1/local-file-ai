import { useCallback, useEffect, useState } from 'react'
import {
  getRenameRecommendations,
  getStructureRecommendations,
  indexSelectedPath,
  type CurrentFileItem,
  type RenameRecommendation,
  type StructureRecommendation,
} from './api/organizeApi'
import AllFilesView from './components/AllFilesView'
import Header from './components/Header'
import MainView from './components/MainView'
import OrganizeView from './components/OrganizedView'
import Sidebar from './components/Sidebar'

type Menu = 'search' | 'organize' | 'files'

const DEFAULT_FOLDER_NAME = 'Documents'

function App() {
  const [currentMenu, setCurrentMenu] = useState<Menu>('search')
  const [selectedPath, setSelectedPath] = useState('')
  const [renameList, setRenameList] = useState<RenameRecommendation[]>([])
  const [structureList, setStructureList] = useState<StructureRecommendation[]>([])
  const [currentFiles, setCurrentFiles] = useState<CurrentFileItem[]>([])
  const [totalFiles, setTotalFiles] = useState(0)

  const loadOrganizeData = useCallback(async () => {
    try {
      const [renameData, structureData] = await Promise.all([
        getRenameRecommendations(),
        getStructureRecommendations(),
      ])

      setRenameList(renameData || [])
      setStructureList(structureData.recommendations || [])
      setCurrentFiles(structureData.currentFiles || [])
      setTotalFiles(structureData.totalFilesCount || 0)
    } catch (error) {
      console.error('초기 데이터 로딩 에러:', error)
    }
  }, [])

  useEffect(() => {
    loadOrganizeData()
  }, [loadOrganizeData])

  const handleSelectFolder = async () => {
    const path = await window.ipcRenderer.invoke('dialog:openDirectory')
    if (path) {
      setSelectedPath(path)
      await indexSelectedPath(path)
      await loadOrganizeData()
    }
  }

  const badgeCount = renameList.length + structureList.length
  const folderName = selectedPath.split(/[\\/]/).filter(Boolean).at(-1) || DEFAULT_FOLDER_NAME

  return (
    <div className="flex h-screen bg-[#F8F9FA] text-gray-800 font-sans antialiased overflow-hidden">
      <Sidebar
        currentMenu={currentMenu}
        onMenuChange={setCurrentMenu}
        badgeCount={badgeCount}
        totalFiles={totalFiles}
        folderName={folderName}
      />

      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <Header
          currentMenu={currentMenu}
          selectedPath={selectedPath}
          onSelectFolder={handleSelectFolder}
        />

        <main className="flex-1 overflow-y-auto flex flex-col">
          {currentMenu === 'search' && <MainView />}

          {currentMenu === 'organize' && (
            <OrganizeView
              renameList={renameList}
              setRenameList={setRenameList}
              structureList={structureList}
              setStructureList={setStructureList}
              currentFiles={currentFiles}
              setCurrentFiles={setCurrentFiles}
              totalFiles={totalFiles}
              onRefreshData={loadOrganizeData}
            />
          )}

          {currentMenu === 'files' && <AllFilesView currentFiles={currentFiles} />}
        </main>
      </div>
    </div>
  )
}

export default App
