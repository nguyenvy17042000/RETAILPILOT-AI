export function SkeletonBar({ className = "" }: { className?: string }) {
  return <div className={`rp-skeleton rounded-[6px] ${className}`.trim()} aria-hidden="true" />;
}

export function HomeSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Đang tải tổng quan cửa hàng">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {[0, 1, 2].map((idx) => (
          <div
            key={idx}
            className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-3"
          >
            <SkeletonBar className="h-3.5 w-28" />
            <SkeletonBar className="h-7 w-40" />
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[1.45fr_1fr] gap-6">
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
          <div className="flex items-center justify-between">
            <SkeletonBar className="h-5 w-40" />
            <SkeletonBar className="h-4 w-24" />
          </div>
          <div className="space-y-4 pt-1">
            {[0, 1, 2, 3].map((row) => (
              <div key={row} className="flex items-center justify-between gap-4">
                <div className="space-y-2 flex-1">
                  <SkeletonBar className="h-4 w-3/5" />
                  <SkeletonBar className="h-3 w-2/5" />
                </div>
                <SkeletonBar className="h-7 w-24 rounded-[6px]" />
              </div>
            ))}
          </div>
        </div>

        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
          <SkeletonBar className="h-5 w-44" />
          <div className="space-y-4 pt-1">
            {[0, 1, 2].map((row) => (
              <div key={row} className="flex items-center justify-between gap-4">
                <div className="space-y-2 flex-1">
                  <SkeletonBar className="h-4 w-3/4" />
                  <SkeletonBar className="h-3 w-1/2" />
                </div>
                <SkeletonBar className="h-4 w-20" />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function ForecastSkeleton() {
  return (
    <div className="space-y-5" aria-busy="true" aria-label="Đang tải dữ liệu dự báo">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {[0, 1].map((idx) => (
          <div
            key={idx}
            className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-3"
          >
            <SkeletonBar className="h-3.5 w-36" />
            <SkeletonBar className="h-8 w-44" />
          </div>
        ))}
      </div>

      <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
        <div className="space-y-2">
          <SkeletonBar className="h-5 w-60" />
          <SkeletonBar className="h-3.5 w-48" />
        </div>
        <div className="h-[240px] flex items-end gap-4 pt-6 px-4">
          <SkeletonBar className="h-[52%] flex-1 rounded-t-[6px]" />
          <SkeletonBar className="h-[68%] flex-1 rounded-t-[6px]" />
          <SkeletonBar className="h-[60%] flex-1 rounded-t-[6px]" />
          <SkeletonBar className="h-[78%] flex-1 rounded-t-[6px]" />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {[0, 1].map((col) => (
          <div
            key={col}
            className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4"
          >
            <SkeletonBar className="h-5 w-48" />
            {[0, 1, 2].map((row) => (
              <div key={row} className="flex items-center justify-between gap-4">
                <div className="space-y-2 flex-1">
                  <SkeletonBar className="h-4 w-3/5" />
                  <SkeletonBar className="h-3 w-2/5" />
                </div>
                <SkeletonBar className="h-5 w-20" />
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

export function InventorySkeleton() {
  return (
    <div
      className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] divide-y divide-[#E3E7E4]"
      aria-busy="true"
      aria-label="Đang tải danh sách tồn kho"
    >
      {[0, 1, 2, 3, 4].map((idx) => (
        <div key={idx} className="p-4 sm:px-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-2 flex-1">
            <div className="flex items-center gap-2">
              <SkeletonBar className="h-4 w-52" />
              <SkeletonBar className="h-5 w-20 rounded-[6px]" />
            </div>
            <SkeletonBar className="h-3.5 w-64" />
          </div>
          <div className="flex items-center gap-3 shrink-0">
            <SkeletonBar className="h-5 w-24" />
            <SkeletonBar className="h-9 w-36 rounded-[8px]" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function OrdersSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Đang tính toán gợi ý nhập hàng">
      <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SkeletonBar className="h-5 w-48" />
          <SkeletonBar className="h-8 w-36" />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <SkeletonBar className="h-12 rounded-[10px]" />
          <SkeletonBar className="h-12 rounded-[10px]" />
          <SkeletonBar className="h-12 rounded-[10px]" />
        </div>
      </div>

      {[0, 1, 2].map((idx) => (
        <div
          key={idx}
          className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex items-center justify-between gap-4"
        >
          <div className="space-y-2 flex-1">
            <SkeletonBar className="h-4 w-2/5" />
            <SkeletonBar className="h-3.5 w-3/5" />
          </div>
          <SkeletonBar className="h-10 w-28 rounded-[8px]" />
        </div>
      ))}
    </div>
  );
}

export function ListRowsSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-2.5" aria-busy="true" aria-label="Đang tải danh sách">
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="rounded-[12px] bg-[#FFFFFF] border border-[#E3E7E4] p-4 flex items-center justify-between gap-4"
        >
          <div className="space-y-2 flex-1">
            <SkeletonBar className="h-4 w-48" />
            <SkeletonBar className="h-3 w-36" />
          </div>
          <SkeletonBar className="h-7 w-24 rounded-[6px]" />
        </div>
      ))}
    </div>
  );
}
