import type { ReactNode } from "react";

import { Table, TableBody, TableCaption, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";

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
  /** Extra classes of every body and footer cell of the column, for example a width. */
  className?: string;
  /** Extra classes of the header cell. */
  headerClassName?: string;
  /** aria-sort of the header cell, for a table sorted by this column. */
  sort?: "ascending" | "descending" | "none";
}

interface DataTableProps<Row> {
  columns: readonly Column<Row>[];
  rows: readonly Row[];
  rowKey: (row: Row, index: number) => string;
  /** Text shown when there are no rows. */
  empty?: ReactNode;
  caption?: ReactNode;
  className?: string;
  rowClassName?: (row: Row, index: number) => string | undefined;
}

// The outer cells line up with the 20px padding of Panel, so a table in a flush panel aligns with its title.
const EDGE = "first:pl-5 last:pr-5";

/** Dense table. Columns say how to draw a cell, so every page gets the same look. */
export function DataTable<Row>({ columns, rows, rowKey, empty = "No rows.", caption, className, rowClassName }: DataTableProps<Row>) {
  const hasFooter = columns.some((column) => column.footer !== undefined);
  const cellClass = (column: Column<Row>) =>
    cn(
      EDGE,
      "align-top whitespace-normal",
      column.numeric && "text-right tabular-nums whitespace-nowrap",
      column.nowrap && "whitespace-nowrap",
      column.className,
    );

  return (
    <Table className={cn("text-[13px]", className)}>
      {caption ? <TableCaption className="mt-0 caption-top px-5 pt-3 pb-1 text-left text-[13px]">{caption}</TableCaption> : null}
      <TableHeader>
        <TableRow>
          {columns.map((column) => (
            <TableHead key={column.id} scope="col" aria-sort={column.sort} className={cn(EDGE, column.numeric && "text-right", column.headerClassName)}>
              {column.header}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.length === 0 ? (
          <TableRow className="hover:bg-transparent">
            <TableCell colSpan={columns.length} className="px-5 py-6 whitespace-normal text-muted-foreground">
              {empty}
            </TableCell>
          </TableRow>
        ) : (
          rows.map((row, index) => (
            <TableRow key={rowKey(row, index)} className={rowClassName?.(row, index)}>
              {columns.map((column) => (
                <TableCell key={column.id} className={cellClass(column)}>
                  {column.cell(row, index)}
                </TableCell>
              ))}
            </TableRow>
          ))
        )}
      </TableBody>
      {hasFooter && rows.length > 0 ? (
        <TableFooter className="font-semibold">
          <TableRow className="hover:bg-transparent">
            {columns.map((column) => (
              <TableCell key={column.id} className={cellClass(column)}>
                {column.footer}
              </TableCell>
            ))}
          </TableRow>
        </TableFooter>
      ) : null}
    </Table>
  );
}
