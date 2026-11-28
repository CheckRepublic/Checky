import type { ReactNode } from "react";

import styles from "./DataTable.module.css";

export interface Column<Row> {
  id: string;
  header: ReactNode;
  /** Right-aligned mono digits. */
  numeric?: boolean;
  /** Keeps the cell on one line. */
  nowrap?: boolean;
  cell: (row: Row, index: number) => ReactNode;
  /** Cell of the totals row. */
  footer?: ReactNode;
}

interface DataTableProps<Row> {
  columns: readonly Column<Row>[];
  rows: readonly Row[];
  rowKey: (row: Row, index: number) => string;
  /** Text shown when there are no rows. */
  empty?: string;
  caption?: string;
}

/** Dense table. Columns say how to draw a cell, so every page gets the same look. */
export function DataTable<Row>({ columns, rows, rowKey, empty = "No rows.", caption }: DataTableProps<Row>) {
  const hasFooter = columns.some((column) => column.footer !== undefined);
  const cellClass = (column: Column<Row>) =>
    [column.numeric ? styles.num : "", column.nowrap ? styles.nowrap : ""].filter(Boolean).join(" ") || undefined;

  return (
    <div className={styles.scroll}>
      <table className={styles.table}>
        {caption ? <caption className={styles.caption}>{caption}</caption> : null}
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.id} scope="col" className={column.numeric ? styles.num : undefined}>
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className={styles.empty}>
                {empty}
              </td>
            </tr>
          ) : (
            rows.map((row, index) => (
              <tr key={rowKey(row, index)}>
                {columns.map((column) => (
                  <td key={column.id} className={cellClass(column)}>
                    {column.cell(row, index)}
                  </td>
                ))}
              </tr>
            ))
          )}
        </tbody>
        {hasFooter && rows.length > 0 ? (
          <tfoot>
            <tr>
              {columns.map((column) => (
                <td key={column.id} className={cellClass(column)}>
                  {column.footer}
                </td>
              ))}
            </tr>
          </tfoot>
        ) : null}
      </table>
    </div>
  );
}
