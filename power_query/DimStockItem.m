let
    Clean = (x as nullable text) as nullable text => if x = null then null else Text.Combine(List.Select(Text.Split(Text.Trim(x), " "), each _ <> ""), " "),
    Norm = (x as nullable text) as nullable text => let c = Clean(x) in if c = null or List.Contains({"", "null", "none", "n/a", "not specified"}, Text.Lower(c)) then null else c,
    FixHeaders = (t as table, canon as list) as table =>
        let
            mapped = List.Transform(Table.ColumnNames(t), (c) =>
                let k = Clean(Text.Replace(c, "#(feff)", ""))
                in {c, List.First(List.Select(canon, each Text.Lower(_) = Text.Lower(k)), k)})
        in Table.RenameColumns(t, mapped),
    ParseNum = (x as nullable text) as nullable number =>
        let
            t = Norm(x),
            u = if t = null then null else Text.Upper(Text.Remove(t, {"$", ",", " "})),
            mult = if u = null then 1 else if Text.EndsWith(u, "M") then 1000000 else if Text.EndsWith(u, "K") then 1000 else 1,
            body = if u = null then null else if mult = 1 then u else Text.Start(u, Text.Length(u) - 1)
        in if body = null then null else try Number.FromText(body, "en-US") * mult otherwise null,
    Source = Csv.Document(File.Contents("E:\power bi project\python_cleaned_csvs\Stock_Item_cleaned.csv"), [Delimiter = ",", Columns = 9, Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Headers = FixHeaders(Promoted, {"Stock Item Key", "Stock Item", "Color", "Selling Package", "Buying Package", "Brand", "Size", "Is Chiller Stock", "Unit Price"}),
    Normalized = Table.TransformColumns(Headers, {
        {"Stock Item Key", each let k = Norm(_) in if k = "0" then "-1" else k, type text},
        {"Stock Item", Clean, type text},
        {"Color", each Text.Proper(Norm(_)), type text},
        {"Selling Package", each Text.Proper(Norm(_)), type text},
        {"Buying Package", Norm, type text},
        {"Brand", Norm, type text},
        {"Size", Norm, type text},
        {"Is Chiller Stock", Norm, type text},
        {"Unit Price", ParseNum, Currency.Type}}),
    FillUnknown = Table.ReplaceValue(Normalized, null, "Unknown", Replacer.ReplaceValue, {"Color", "Selling Package", "Buying Package", "Size"}),
    Unknown = #table({"Stock Item Key", "Stock Item", "Color", "Selling Package", "Buying Package", "Brand", "Size", "Is Chiller Stock", "Unit Price"}, {{"-1", "Unknown", "Unknown", "Unknown", "Unknown", null, "Unknown", "False", 0}}),
    WithUnknown = if List.Contains(FillUnknown[Stock Item Key], "-1") then FillUnknown else Table.Combine({FillUnknown, Unknown}),
    Typed = Table.TransformColumnTypes(WithUnknown, {{"Stock Item Key", Int64.Type}, {"Stock Item", type text}, {"Color", type text}, {"Selling Package", type text}, {"Buying Package", type text}, {"Brand", type text}, {"Size", type text}, {"Is Chiller Stock", type logical}, {"Unit Price", Currency.Type}}, "en-US"),
    Result = Table.Distinct(Typed)
in
    Result