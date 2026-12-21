import { useState } from 'react'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { CombinedAIPanel } from '@/components/app/CombinedAIPanel'
import { FieldsPanel } from '@/components/app/FieldsPanel'
import { LayoutLMv3Panel } from '@/components/app/LayoutLMv3Panel'
import { TextPanel } from '@/components/app/TextPanel'
import type { DocDetail } from '@/types/api'

export function DataPanel({ doc }: { doc: DocDetail }) {
  const [tab, setTab] = useState('fields')

  return (
    <Tabs value={tab} onValueChange={setTab} className="gap-0">
      <div className="sticky top-0 z-10 border-b bg-background/90 px-4 py-2 backdrop-blur">
        <TabsList className="grid w-full grid-cols-4">
          <TabsTrigger value="fields" className="text-xs">Rules</TabsTrigger>
          <TabsTrigger value="layoutlmv3" className="text-xs">LayoutLMv3</TabsTrigger>
          <TabsTrigger value="combined" className="text-xs">Combined AI</TabsTrigger>
          <TabsTrigger value="text" className="text-xs">Text</TabsTrigger>
        </TabsList>
      </div>
      <TabsContent value="fields"><FieldsPanel doc={doc} /></TabsContent>
      <TabsContent value="layoutlmv3"><LayoutLMv3Panel doc={doc} active={tab === 'layoutlmv3'} /></TabsContent>
      <TabsContent value="combined"><CombinedAIPanel doc={doc} active={tab === 'combined'} /></TabsContent>
      <TabsContent value="text"><TextPanel doc={doc} /></TabsContent>
    </Tabs>
  )
}
