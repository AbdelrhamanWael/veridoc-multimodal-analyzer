import { Loader2 } from 'lucide-react'
import { AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'

export function DeleteDialog({ open, onOpenChange, names, onConfirm, pending }: {
  open: boolean
  onOpenChange: (v: boolean) => void
  names: string[]
  onConfirm: () => void
  pending?: boolean
}) {
  const many = names.length > 1
  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{many ? `Delete ${names.length} documents?` : 'Delete this document?'}</AlertDialogTitle>
          <AlertDialogDescription>
            {many ? 'These documents' : <strong className="break-all font-medium text-foreground">{names[0]}</strong>}
            {many ? '' : ' '}will be removed permanently, together with the stored file, extracted fields, chat history and search index. This cannot be undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={pending}>Cancel</AlertDialogCancel>
          <Button variant="destructive" onClick={onConfirm} disabled={pending} data-testid="confirm-delete">
            {pending && <Loader2 className="animate-spin" />} Delete
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
