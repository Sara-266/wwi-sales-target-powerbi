let
    Clean = (x as nullable text) as nullable text => if x = null then null else Text.Combine(List.Select(Text.Split(Text.Trim(x), " "), each _ <> ""), " "),
    FixHeaders = (t as table, canon as list) as table =>
        let
            mapped = List.Transform(Table.ColumnNames(t), (c) =>
                let k = Clean(Text.Replace(c, "#(feff)", ""))
                in {c, List.First(List.Select(canon, each Text.Lower(_) = Text.Lower(k)), k)})
        in Table.RenameColumns(t, mapped),
    ToDate = (t as nullable text) as nullable date =>
        let s = Clean(t)
        in if s = null or Text.Length(s) < 10 then null
           else try Date.FromText(Text.Replace(Text.Start(s, 10), "/", "-"), [Format = "yyyy-MM-dd", Culture = "en-US"]) otherwise null,
    KeySet = (keys as list) as record =>
        let k = List.Distinct(List.Transform(List.Select(keys, each _ <> null), Text.From))
        in Record.FromList(List.Repeat({true}, List.Count(k)), k),
    Has = (r as record, k as nullable number) as logical => k <> null and Record.HasFields(r, Text.From(k)),
    Remap = (r as record, k as nullable number, u as number) as number => if Has(r, k) then k else u,
    Source = Csv.Document(File.Contents("E:\power bi project\python_cleaned_csvs\Sale_cleaned.csv"), [Delimiter = ",", Columns = 17, Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Headers = FixHeaders(Promoted, {"Sale Key", "City Key", "Customer Key", "Stock Item Key", "Invoice Date Key", "Delivery Date Key", "Salesperson Key", "WWI Invoice ID", "Quantity", "Unit Price", "Tax Rate", "Total Excluding Tax", "Tax Amount", "Profit", "Total Including Tax", "Total Dry Items", "Total Chiller Items"}),
    Trimmed = Table.TransformColumns(Headers, List.Transform(Table.ColumnNames(Headers), each {_, Clean, type text})),
    Dates = Table.TransformColumns(Trimmed, {{"Invoice Date Key", ToDate, type nullable date}, {"Delivery Date Key", ToDate, type nullable date}}),
    Typed = Table.TransformColumnTypes(Dates, {
        {"Sale Key", Int64.Type}, {"City Key", Int64.Type}, {"Customer Key", Int64.Type}, {"Stock Item Key", Int64.Type},
        {"Salesperson Key", Int64.Type}, {"WWI Invoice ID", Int64.Type}, {"Quantity", Int64.Type},
        {"Unit Price", Currency.Type}, {"Tax Rate", type number}, {"Total Excluding Tax", Currency.Type},
        {"Tax Amount", Currency.Type}, {"Profit", Currency.Type}, {"Total Including Tax", Currency.Type},
        {"Total Dry Items", Int64.Type}, {"Total Chiller Items", Int64.Type}}, "en-US"),
    InvoiceMap = Table.Group(Typed, {"WWI Invoice ID"}, {{"Invoice Fill", each List.Max([Invoice Date Key]), type nullable date}}),
    Joined = Table.NestedJoin(Typed, {"WWI Invoice ID"}, InvoiceMap, {"WWI Invoice ID"}, "Map", JoinKind.LeftOuter),
    Expanded = Table.ExpandTableColumn(Joined, "Map", {"Invoice Fill"}),
    Filled = Table.AddColumn(Expanded, "Invoice Date", each if [Invoice Date Key] = null then [Invoice Fill] else [Invoice Date Key], type nullable date),
    Swapped = Table.RenameColumns(Table.RemoveColumns(Filled, {"Invoice Date Key", "Invoice Fill"}), {{"Invoice Date", "Invoice Date Key"}}),
    Ordered = Table.ReorderColumns(Swapped, {"Sale Key", "City Key", "Customer Key", "Stock Item Key", "Invoice Date Key", "Delivery Date Key", "Salesperson Key", "WWI Invoice ID", "Quantity", "Unit Price", "Tax Rate", "Total Excluding Tax", "Tax Amount", "Profit", "Total Including Tax", "Total Dry Items", "Total Chiller Items"}),
    Distinct = Table.Distinct(Ordered),
    CityRec = KeySet(DimCity[City Key]),
    CustRec = KeySet(DimCustomer[Customer Key]),
    EmpRec = KeySet(DimEmployee[Employee Key]),
    StockRec = KeySet(DimStockItem[Stock Item Key]),
    StockZero = Table.TransformColumns(Distinct, {{"Stock Item Key", each if _ = 0 then -1 else _, Int64.Type}}),
    Flagged = Table.AddColumn(StockZero, "Orphan Key Flag", each not (Has(CityRec, [City Key]) and Has(CustRec, [Customer Key]) and Has(EmpRec, [Salesperson Key]) and Has(StockRec, [Stock Item Key])), type logical),
    Remapped = Table.TransformColumns(Flagged, {
        {"City Key", each Remap(CityRec, _, 0), Int64.Type},
        {"Customer Key", each Remap(CustRec, _, 0), Int64.Type},
        {"Salesperson Key", each Remap(EmpRec, _, 0), Int64.Type},
        {"Stock Item Key", each Remap(StockRec, _, -1), Int64.Type}})
in
    Remapped