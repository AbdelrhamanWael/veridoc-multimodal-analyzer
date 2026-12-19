import { Outlet, useLocation } from 'react-router'
import { AnimatePresence, motion } from 'motion/react'
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet'
import { Sidebar, SidebarContent } from '@/components/app/Sidebar'
import { Topbar } from '@/components/app/Topbar'
import { UploadDialog } from '@/components/app/UploadDialog'
import { CommandSearch } from '@/components/app/CommandSearch'
import { useUi } from '@/store/ui'

export function AppShell() {
  const mobileOpen = useUi((s) => s.mobileNavOpen)
  const setMobile = useUi((s) => s.setMobileNav)
  const { pathname } = useLocation()
  const workspace = /^\/documents\/[^/]+/.test(pathname)
  return (
    <div className="flex h-dvh overflow-hidden bg-background">
      <Sidebar />
      <Sheet open={mobileOpen} onOpenChange={setMobile}>
        <SheetContent side="left" className="w-[272px] bg-sidebar p-0" aria-describedby={undefined}>
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <SheetDescription className="sr-only">Main navigation</SheetDescription>
          <SidebarContent onNavigate={() => setMobile(false)} />
        </SheetContent>
      </Sheet>
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar />
        <main className={workspace ? 'min-h-0 flex-1 overflow-hidden' : 'min-h-0 flex-1 overflow-y-auto'}>
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={pathname.split('/').slice(0, 3).join('/')}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.18 }}
              className={workspace ? 'h-full' : 'mx-auto w-full max-w-[1280px] px-4 py-6 sm:px-6 lg:px-8'}
            >
              <Outlet />
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
      <UploadDialog />
      <CommandSearch />
    </div>
  )
}
