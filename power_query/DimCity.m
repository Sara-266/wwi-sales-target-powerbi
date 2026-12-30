let
    Clean = (x as nullable text) as nullable text => if x = null then null else Text.Combine(List.Select(Text.Split(Text.Trim(x), " "), each _ <> ""), " "),
    Norm = (x as nullable text) as nullable text => let c = Clean(x) in if c = null or List.Contains({"", "null", "none", "n/a", "not specified"}, Text.Lower(c)) then null else c,
    FixHeaders = (t as table, canon as list) as table =>
        let
            mapped = List.Transform(Table.ColumnNames(t), (c) =>
                let k = Clean(Text.Replace(c, "#(feff)", ""))
                in {c, List.First(List.Select(canon, each Text.Lower(_) = Text.Lower(k)), k)})
        in Table.RenameColumns(t, mapped),
    Source = Csv.Document(File.Contents("E:\power bi project\python_cleaned_csvs\City_cleaned.csv"), [Delimiter = ",", Columns = 4, Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Headers = FixHeaders(Promoted, {"City Key", "City", "Location", "State Province Key"}),
    Normalized = Table.TransformColumns(Headers, {
        {"City Key", Norm, type text},
        {"City", each Text.Proper(Norm(_)), type text},
        {"Location", Norm, type text},
        {"State Province Key", Norm, type text}}),
    Unknown = #table({"City Key", "City", "Location", "State Province Key"}, {{"0", "Unknown", null, "0"}}),
    WithUnknown = if List.Contains(Normalized[City Key], "0") then Normalized else Table.Combine({Normalized, Unknown}),
    Typed = Table.TransformColumnTypes(WithUnknown, {{"City Key", Int64.Type}, {"City", type text}, {"Location", type text}, {"State Province Key", Int64.Type}}, "en-US"),
    Result = Table.Distinct(Typed)
in
    Result