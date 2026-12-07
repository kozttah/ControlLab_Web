% ControlLab Web | Canonical SDP (offline coefficient snapshot).
% Every cone is F0 + sum(x(k) * Fk) >= 0 (PSD); strict margins are already in F0.
% Coordinates skipped by DSL guards or canonical fusion are already omitted.
% Decision-vector mapping (one-based indices; matrix coordinates are row, column):
% P: x(1..1), (1,1); off-diagonal entries are mirrored
% N[1]: x(2..2), (1,1)
% N[2]: x(3..3), (1,1)

x = sdpvar(3, 1);
Constraints = [];
block_names = {};
blocks = {
    {'lmi_0', 1, [-0.0001], {{1, [1], [1], [1]}}};
    {'lmi_1_i=1,k=1', 1, [-0.0001], {{1, [1], [1], [-0.4]}, {2, [1], [1], [32]}}};
    {'lmi_2_i=1,k=2', 1, [-0.0001], {{1, [1], [1], [5.6]}, {2, [1], [1], [36]}}};
    {'lmi_3_i=2,k=1', 1, [-0.0001], {{1, [1], [1], [5.6]}, {3, [1], [1], [36]}}};
    {'lmi_4_i=2,k=2', 1, [-0.0001], {{1, [1], [1], [11.6]}, {3, [1], [1], [40]}}};
    {'lmi_5_i=1,j=2,k=1', 1, [-0.0001], {{1, [1], [1], [5.2]}, {2, [1], [1], [36]}, {3, [1], [1], [32]}}};
    {'lmi_6_i=1,j=2,k=2', 1, [-0.0001], {{1, [1], [1], [17.2]}, {2, [1], [1], [40]}, {3, [1], [1], [36]}}};
};

% Unquantified constraint.
level0 = [1];
for block_id = level0
    block = blocks{block_id};
    name = block{1};
    dim = block{2};
    F = sparse(block{3});
    terms = block{4};
    for t = 1:numel(terms)
        term = terms{t};
        F = F + x(term{1}) * sparse(term{2}, term{3}, term{4}, dim, dim);
    end
    F = F + 0 * x(1) * speye(dim);
    Constraints = [Constraints, F >= 0];
    block_names{end + 1} = name;
end

% Canonical bindings: i, k.
level0 = {1, {1, [2]; 2, [3]}; 2, {1, [4]; 2, [5]}};
for row1 = 1:size(level0, 1)
    index1 = level0{row1, 1};
    level1 = level0{row1, 2};
    for row2 = 1:size(level1, 1)
        index2 = level1{row2, 1};
        level2 = level1{row2, 2};
        for block_id = level2
            block = blocks{block_id};
            name = block{1};
            dim = block{2};
            F = sparse(block{3});
            terms = block{4};
            for t = 1:numel(terms)
                term = terms{t};
                F = F + x(term{1}) * sparse(term{2}, term{3}, term{4}, dim, dim);
            end
            F = F + 0 * x(1) * speye(dim);
            Constraints = [Constraints, F >= 0];
            block_names{end + 1} = name;
        end
    end
end

% Canonical bindings: i, j, k.
level0 = {1, {2, {1, [6]; 2, [7]}}};
for row1 = 1:size(level0, 1)
    index1 = level0{row1, 1};
    level1 = level0{row1, 2};
    for row2 = 1:size(level1, 1)
        index2 = level1{row2, 1};
        level2 = level1{row2, 2};
        for row3 = 1:size(level2, 1)
            index3 = level2{row3, 1};
            level3 = level2{row3, 2};
            for block_id = level3
                block = blocks{block_id};
                name = block{1};
                dim = block{2};
                F = sparse(block{3});
                terms = block{4};
                for t = 1:numel(terms)
                    term = terms{t};
                    F = F + x(term{1}) * sparse(term{2}, term{3}, term{4}, dim, dim);
                end
                F = F + 0 * x(1) * speye(dim);
                Constraints = [Constraints, F >= 0];
                block_names{end + 1} = name;
            end
        end
    end
end

Objective = [0, 0, 0] * x + 0;
% To solve, call optimize(Constraints, Objective, sdpsettings('solver', '...')).
