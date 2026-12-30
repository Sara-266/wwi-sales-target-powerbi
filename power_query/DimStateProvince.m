let
    Clean = (x as nullable text) as nullable text => if x = null then null else Text.Combine(List.Select(Text.Split(Text.Trim(x), " "), each _ <> ""), " "),
    Norm = (x as nullable text) as nullable text => let c = Clean(x) in if c = null or List.Contains({"", "null", "none", "n/a", "not specified"}, Text.Lower(c)) then null else c,
    FixHeaders = (t as table, canon as list) as table =>
        let
            mapped = List.Transform(Table.ColumnNames(t), (c) =>
                let k = Clean(Text.Replace(c, "#(feff)", ""))
                in {c, List.First(List.Select(canon, each Text.Lower(_) = Text.Lower(k)), k)})
        in Table.RenameColumns(t, mapped),
    Source = Csv.Document(File.Contents("E:\power bi project\python_cleaned_csvs\State_Province_cleaned.csv"), [Delimiter = ",", Columns = 7, Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Headers = FixHeaders(Promoted, {"State Province Key", "State Province", "Country", "Continent", "Sales Territory", "Region", "Subregion"}),
    Normalized = Table.TransformColumns(Headers, {
        {"State Province Key", Norm, type text},
        {"State Province", each Text.Proper(Norm(_)), type text},
        {"Country", Clean, type text},
        {"Continent", Norm, type text},
        {"Sales Territory", each Text.Proper(Norm(_)), type text},
        {"Region", Norm, type text},
        {"Subregion", Norm, type text}}),
    FillUnknown = Table.ReplaceValue(Normalized, null, "Unknown", Replacer.ReplaceValue, {"Continent", "Sales Territory", "Region", "Subregion"}),
    Unknown = #table({"State Province Key", "State Province", "Country", "Continent", "Sales Territory", "Region", "Subregion"}, {{"0", "Unknown", "Unknown", "Unknown", "Unknown", "Unknown", "Unknown"}}),
    WithUnknown = if List.Contains(FillUnknown[State Province Key], "0") then FillUnknown else Table.Combine({FillUnknown, Unknown}),
    Typed = Table.TransformColumnTypes(WithUnknown, {{"State Province Key", Int64.Type}, {"State Province", type text}, {"Country", type text}, {"Continent", type text}, {"Sales Territory", type text}, {"Region", type text}, {"Subregion", type text}}, "en-US"),
    Result = Table.Distinct(Typed)
in
    Result