import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { FieldsPanel } from '@/components/app/FieldsPanel'
import { TextPanel } from '@/components/app/TextPanel'
import type { DocDetail } from '@/types/api'

export function DataPanel({ doc }: { doc: DocDetail }) {
  return (
    <Tabs defaultValue="fields" className="gap-0">
      <div className="sticky top-0 z-10 border-b bg-background/90 px-4 py-2 backdrop-blur">
        <TabsList className="grid w-full grid-cols-2">
          <TabsTrigger value="fields">Analysis</TabsTrigger>
          <TabsTrigger value="text">Text</TabsTrigger>
        </TabsList>
      </div>
      <TabsContent value="fields"><FieldsPanel doc={doc} /></TabsContent>
      <TabsContent value="text"><TextPanel doc={doc} /></TabsContent>
    </Tabs>
  )
}
