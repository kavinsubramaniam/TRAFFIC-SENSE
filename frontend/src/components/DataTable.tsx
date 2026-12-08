type Column<T> = {
  key: string;
  header: string;
  render: (row: T) => React.ReactNode;
};

type DataTableProps<T> = {
  title: string;
  description: string;
  columns: Column<T>[];
  rows: T[];
  emptyText: string;
  tableWrapClassName?: string;
};

export function DataTable<T>({
  title,
  description,
  columns,
  rows,
  emptyText,
  tableWrapClassName
}: DataTableProps<T>) {
  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>{title}</h2>
          <p>{description}</p>
        </div>
      </div>

      {rows.length === 0 ? (
        <div className="empty-state">{emptyText}</div>
      ) : (
        <div className={tableWrapClassName ? `table-wrap ${tableWrapClassName}` : "table-wrap"}>
          <table>
            <thead>
              <tr>
                {columns.map((column) => (
                  <th key={column.key}>{column.header}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={index}>
                  {columns.map((column) => (
                    <td key={column.key}>{column.render(row)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
