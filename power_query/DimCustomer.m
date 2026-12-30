let
    Clean = (x as nullable text) as nullable text => if x = null then null else Text.Combine(List.Select(Text.Split(Text.Trim(x), " "), each _ <> ""), " "),
    Norm = (x as nullable text) as nullable text => let c = Clean(x) in if c = null or List.Contains({"", "null", "none", "n/a", "not specified"}, Text.Lower(c)) then null else c,
    FixHeaders = (t as table, canon as list) as table =>
        let
            mapped = List.Transform(Table.ColumnNames(t), (c) =>
                let k = Clean(Text.Replace(c, "#(feff)", ""))
                in {c, List.First(List.Select(canon, each Text.Lower(_) = Text.Lower(k)), k)})
        in Table.RenameColumns(t, mapped),
    ProperCust = (t as nullable text) as nullable text =>
        if t = null then null else
        let p = Text.Proper(t), n = Text.Length(p)
        in if n > 5 and Text.EndsWith(p, ")") and Text.Middle(p, n - 5, 2) = ", " then Text.Start(p, n - 3) & Text.Upper(Text.Middle(p, n - 3, 2)) & ")" else p,
    ParseNum = (x as nullable text) as nullable number =>
        let
            t = Norm(x),
            u = if t = null then null else Text.Upper(Text.Remove(t, {"$", ",", " "})),
            mult = if u = null then 1 else if Text.EndsWith(u, "M") then 1000000 else if Text.EndsWith(u, "K") then 1000 else 1,
            body = if u = null then null else if mult = 1 then u else Text.Start(u, Text.Length(u) - 1)
        in if body = null then null else try Number.FromText(body, "en-US") * mult otherwise null,
    Source = Csv.Document(File.Contents("E:\power bi project\python_cleaned_csvs\Customer_cleaned.csv"), [Delimiter = ",", Columns = 8, Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Headers = FixHeaders(Promoted, {"Customer Key", "Customer", "Bill To Customer", "Category", "Buying Group", "Primary Contact", "Postal Code", "Credit Limit"}),
    Normalized = Table.TransformColumns(Headers, {
        {"Customer Key", Norm, type text},
        {"Customer", each ProperCust(Norm(_)), type text},
        {"Bill To Customer", Norm, type text},
        {"Category", each Text.Proper(Norm(_)), type text},
        {"Buying Group", each Text.Proper(Norm(_)), type text},
        {"Primary Contact", Norm, type text},
        {"Postal Code", Norm, type text},
        {"Credit Limit", ParseNum, Currency.Type}}),
    FillUnknown = Table.ReplaceValue(Normalized, null, "Unknown", Replacer.ReplaceValue, {"Bill To Customer", "Category", "Buying Group", "Primary Contact"}),
    Unknown = #table({"Customer Key", "Customer", "Bill To Customer", "Category", "Buying Group", "Primary Contact", "Postal Code", "Credit Limit"}, {{"0", "Unknown", "Unknown", "Unknown", "Unknown", "Unknown", null, null}}),
    WithUnknown = if List.Contains(FillUnknown[Customer Key], "0") then FillUnknown else Table.Combine({FillUnknown, Unknown}),
    Typed = Table.TransformColumnTypes(WithUnknown, {{"Customer Key", Int64.Type}, {"Customer", type text}, {"Bill To Customer", type text}, {"Category", type text}, {"Buying Group", type text}, {"Primary Contact", type text}, {"Postal Code", type text}, {"Credit Limit", Currency.Type}}, "en-US"),
    Result = Table.Distinct(Typed)
in
    Result