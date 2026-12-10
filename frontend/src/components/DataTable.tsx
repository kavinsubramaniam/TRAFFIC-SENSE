/**
 * MODULE: DataTable.tsx
 *
 * Purpose:
 *     Generic table used by every list page.
 *
 * Responsibilities:
 *     - Describe a column (Column).
 *     - Render a titled table panel, or an empty state (DataTable).
 */

/**
 * Purpose:
 *     One table column: its header and how to render a row's cell.
 *
 * Attributes:
 *     key:
 *         Unique React key for the column.
 *     header:
 *         Header text.
 *     render:
 *         Function that returns the cell for one row.
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Defined by each page as a constant array and passed to DataTable on every
 *     render.
 */
type Column<T> = {
  key: string;
  header: string;
  render: (row: T) => React.ReactNode;
};

/**
 * Purpose:
 *     Props of DataTable.
 *
 * Attributes:
 *     title:
 *         Panel heading.
 *     description:
 *         Text under the heading.
 *     columns:
 *         Column definitions.
 *     rows:
 *         The data, one item per row.
 *     emptyText:
 *         Shown instead of the table when rows is empty.
 *     tableWrapClassName:
 *         Extra class for the scroll container.
 *
 * Main operations:
 *     None: it only holds data.
 *
 * Lifecycle:
 *     Created by React from the JSX attributes on every render of the parent,
 *     and replaced on the next render.
 */
type DataTableProps<T> = {
  title: string;
  description: string;
  columns: Column<T>[];
  rows: T[];
  emptyText: string;
  tableWrapClassName?: string;
};

/**
 * Purpose:
 *     A titled table panel, or an empty-state message when there are no rows.
 *
 * Inputs:
 *     title:
 *         Panel heading.
 *     description:
 *         Text under the heading.
 *     columns:
 *         Column definitions.
 *     rows:
 *         The data, one item per row.
 *     emptyText:
 *         Shown instead of the table when rows is empty.
 *     tableWrapClassName:
 *         Extra class for the scroll container.
 *
 * Process:
 *     1. Show the heading and description.
 *     2. If there are no rows, show emptyText.
 *     3. Otherwise render a header cell per column and, for each row, call each
 *        column's render().
 *
 * Output:
 *     The panel element.
 */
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
                // Rows have no shared ID field, and the lists are read-only, so the
                // index is a safe key here.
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
