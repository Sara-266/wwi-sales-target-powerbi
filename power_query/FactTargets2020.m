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
    Months = {"January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"},
    Source = Csv.Document(File.Contents("E:\power bi project\python_cleaned_csvs\Targets_for_2020_cleaned.csv"), [Delimiter = ",", Columns = 14, Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    HeaderRow = List.PositionOf(Table.Column(Source, "Column1"), "buying group", Occurrence.First, (a, b) => Text.Lower(Clean(Text.From(a))) = b),
    Skipped = Table.Skip(Source, HeaderRow),
    Promoted = Table.PromoteHeaders(Skipped, [PromoteAllScalars = true]),
    Headers = FixHeaders(Promoted, {"Buying Group", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December", "Year Target"}),
    Groups = Table.TransformColumns(Headers, {{"Buying Group", each Text.Proper(Norm(_)), type text}}),
    Rows = Table.SelectRows(Groups, each [Buying Group] <> null and Text.Lower([Buying Group]) <> "buying group total"),
    Dedup = Table.Distinct(Rows, {"Buying Group"}),
    NoYear = Table.RemoveColumns(Dedup, {"Year Target"}),
    Unpivoted = Table.UnpivotOtherColumns(NoYear, {"Buying Group"}, "Month", "Sales Target"),
    Parsed = Table.TransformColumns(Unpivoted, {{"Sales Target", ParseNum, Currency.Type}}),
    AddNo = Table.AddColumn(Parsed, "Month Number", each List.PositionOf(Months, [Month]) + 1, Int64.Type),
    AddDate = Table.AddColumn(AddNo, "Target Date", each #date(2020, [Month Number], 1), type date),
    Result = Table.ReorderColumns(Table.TransformColumnTypes(AddDate, {{"Buying Group", type text}, {"Month", type text}}), {"Buying Group", "Month", "Month Number", "Target Date", "Sales Target"})
in
    Result