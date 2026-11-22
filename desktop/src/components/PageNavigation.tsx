import { useCallback, useEffect, useState } from 'react';

interface PageNavigationProps {
  totalPages?: number;
  currentPage?: number;
  onPageChange?: (page: number) => void;
}

export function PageNavigation({ totalPages = 1, currentPage = 1, onPageChange }: PageNavigationProps) {
  const [page, setPage] = useState(currentPage);

  const goToPage = useCallback((newPage: number) => {
    const clamped = Math.max(1, Math.min(newPage, totalPages));
    setPage(clamped);
    onPageChange?.(clamped);
  }, [totalPages, onPageChange]);

  // Keyboard navigation: Page Up / Page Down
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'PageUp') {
        e.preventDefault();
        goToPage(page - 1);
      } else if (e.key === 'PageDown') {
        e.preventDefault();
        goToPage(page + 1);
      } else if (e.key === 'Home') {
        e.preventDefault();
        goToPage(1);
      } else if (e.key === 'End') {
        e.preventDefault();
        goToPage(totalPages);
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [page, totalPages, goToPage]);

  return (
    <div className="flex items-center justify-between px-4 py-3 border-t border-slate-800 bg-slate-950/50 flex-shrink-0">
      <div className="flex items-center gap-2 text-xs text-slate-400">
        <span>Page {page} of {totalPages}</span>
      </div>
      <div className="flex items-center gap-1">
        <button
          onClick={() => goToPage(1)}
          disabled={page <= 1}
          className="px-2 py-1 text-xs rounded hover:bg-slate-800 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
          title="First page (Home)"
        >
          ≪
        </button>
        <button
          onClick={() => goToPage(page - 1)}
          disabled={page <= 1}
          className="px-2.5 py-1 text-xs rounded hover:bg-slate-800 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
          title="Previous page (Page Up)"
        >
          ‹
        </button>
        <button
          onClick={() => goToPage(page + 1)}
          disabled={page >= totalPages}
          className="px-2.5 py-1 text-xs rounded hover:bg-slate-800 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
          title="Next page (Page Down)"
        >
          ›
        </button>
        <button
          onClick={() => goToPage(totalPages)}
          disabled={page >= totalPages}
          className="px-2 py-1 text-xs rounded hover:bg-slate-800 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
          title="Last page (End)"
        >
          ≫
        </button>
      </div>
    </div>
  );
}
