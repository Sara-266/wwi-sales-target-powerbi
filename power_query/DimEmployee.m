let
    Clean = (x as nullable text) as nullable text => if x = null then null else Text.Combine(List.Select(Text.Split(Text.Trim(x), " "), each _ <> ""), " "),
    Norm = (x as nullable text) as nullable text => let c = Clean(x) in if c = null or List.Contains({"", "null", "none", "n/a", "not specified"}, Text.Lower(c)) then null else c,
    FixHeaders = (t as table, canon as list) as table =>
        let
            mapped = List.Transform(Table.ColumnNames(t), (c) =>
                let k = Clean(Text.Replace(c, "#(feff)", ""))
                in {c, List.First(List.Select(canon, each Text.Lower(_) = Text.Lower(k)), k)})
        in Table.RenameColumns(t, mapped),
    FixTitle = (t as nullable text) as nullable text =>
        let n = Norm(t)
        in if n = null then null
           else if List.Contains({"salesperson", "salesrep", "salesrepresentative"}, Text.Lower(Text.Remove(n, {" "}))) then "Salesperson"
           else Text.Proper(n),
    ToDT = (t as nullable text, openEnd as nullable datetime) as nullable datetime =>
        let s = Clean(t)
        in if s = null or Text.StartsWith(s, "#") or Text.Lower(s) = "null" or Text.Length(s) < 19 then openEnd
           else try DateTime.FromText(Text.Start(s, 19), [Format = "yyyy-MM-dd HH:mm:ss", Culture = "en-US"]) otherwise openEnd,
    Source = Csv.Document(File.Contents("E:\power bi project\python_cleaned_csvs\Employee_cleaned.csv"), [Delimiter = ",", Columns = 7, Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Headers = FixHeaders(Promoted, {"Employee Key", "Parent Employee Key", "Employee", "Title", "Email", "Valid From", "Valid To"}),
    Normalized = Table.TransformColumns(Headers, {
        {"Employee Key", Norm, type text},
        {"Parent Employee Key", Norm, type text},
        {"Employee", each Text.Proper(Norm(_)), type text},
        {"Title", each let t = FixTitle(_) in if t = null then "Unknown" else t, type text},
        {"Email", each Text.Lower(Norm(_)), type text},
        {"Valid From", each ToDT(_, null), type nullable datetime},
        {"Valid To", each ToDT(_, #datetime(9999, 12, 31, 23, 59, 59)), type nullable datetime}}),
    Unknown = #table(
        type table [Employee Key = text, Parent Employee Key = text, Employee = text, Title = text, Email = text, Valid From = nullable datetime, Valid To = nullable datetime],
        {{"0", null, "Unknown", "Unknown", null, null, #datetime(9999, 12, 31, 23, 59, 59)}}),
    WithUnknown = if List.Contains(Normalized[Employee Key], "0") then Normalized else Table.Combine({Normalized, Unknown}),
    Typed = Table.TransformColumnTypes(WithUnknown, {{"Employee Key", Int64.Type}, {"Parent Employee Key", Int64.Type}, {"Employee", type text}, {"Title", type text}, {"Email", type text}, {"Valid From", type datetime}, {"Valid To", type datetime}}, "en-US"),
    Result = Table.Distinct(Typed)
in
    Result