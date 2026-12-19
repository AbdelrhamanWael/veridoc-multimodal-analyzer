import { pdfjs } from 'react-pdf'

// The worker must be the same pdfjs-dist version that react-pdf bundles (both 6.5.438, pinned by react-pdf).
pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString()

export { pdfjs }
