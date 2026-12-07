% T-PH15-05F: MATLAB com YALMIP no path; não chama solver.
run(fullfile(fileparts(mfilename('fullpath')), 'observador.m'));
expected = [1, 0, 0; -0.4, 32, 0; 5.6, 36, 0; 5.6, 0, 36; ...
            11.6, 0, 40; 5.2, 36, 32; 17.2, 40, 36];
tol = 1e-9;
% O objeto lmi é escalar; length(Constraints) conta as restrições que contém.
assert(length(Constraints) == 7 && numel(block_names) == 7);
assign(x, zeros(3, 1));
origin = check(Constraints);
origin = origin(:);
assert(all(abs(origin + 1e-4) < tol), 'Margem estrita incorreta.');
actual = zeros(7, 3);
basis = eye(3);
for column = 1:3
    assign(x, basis(:, column));
    residual = check(Constraints);
    actual(:, column) = residual(:) - origin;
end
max_error = max(max(abs(actual - expected)));
disp(table(block_names(:), origin, actual));
assert(max_error < tol, 'Erro de coeficiente maior que a tolerância.');
fprintf('T-PH15-05F YALMIP: erro máximo %.17g; MATLAB %s\n', max_error, version);
